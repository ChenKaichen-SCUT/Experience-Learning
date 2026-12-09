"""Reconstruct exactly what each isolated predictor could read; deterministic scoring and mask replay."""
from collections import defaultdict
import gzip
import math
import random
import struct

from shared4 import HERE,ONE,OUT,THREE,TWO,content,fh,get,jl,seed,sha,tag,ungz
from matching4 import START_METHODS,STATE_METHODS,dispatch,query
from state_context_encoder import parts,key

def old_predictions():
    vis=get(THREE/"visible_tasks.json");ctx={t:{"I":v["visible_sha256"]} for t,v in vis.items()}
    train=[dict(id=f["feedback_id"],t=f["target"],h=f["content_id"],slot=f["slot"],comp=f["companion_sha256"],label=f["outcome_pair"]) for f in jl(THREE/"experience_feedback.jsonl")]
    ds={"I":ungz(THREE/"context_distances.json.gz")};fs=get(OUT/"local_prediction_freeze.json")
    prior={(p["split"],p["t"],p["mode"]):p for p in jl(THREE/"selection_predictions.jsonl") if p["mode"]!="joint"}
    for name,s in get(THREE/"split_manifest.json")["jobs"].items():
        pp=OUT/"local_predictions"/(name+".json.gz");assert fh(pp)==fs[name]
        res=ungz(pp)
        assert res==dispatch(train,s["train_games"],[query(t,k,vis[t],ctx[t]) for t in s["test_games"] for k in (1,2)],ctx,ds,START_METHODS)
        for p in res["predictions"]:
            prev=prior[name,p["t"],str(p["slot"])]
            for m,g,field in (("Global","G3","g"),("Original-Kernel","G4","k")):
                z=p["methods"][m]
                for suffix in ("F","R"):
                    assert z[suffix][0]==prev["actions"][g+suffix][0]
                assert len(z["scores"])==len(prev["scores"])
                for x,y in zip(z["scores"],prev["scores"],strict=True):
                    assert x["h"]==y["h"] and x["utility"]==y[field]

def geom(stage,oldvec=None):
    vec={} if oldvec is None else oldvec.copy()
    meta=get(OUT/(stage+"_encoding.json"));geo=ungz(OUT/(stage+"_geometry.json.gz"))
    b=gzip.decompress((OUT/(stage+"_vectors.f32.gz")).read_bytes())
    assert sha(b)==meta["vectors_sha256"] and len(b)==len(meta["keys"])*768*4
    assert meta["capacity"]==384 and meta["special_tokens"]>0
    for k,row in zip(meta["keys"],struct.iter_unpack("<768f",b),strict=True):
        assert k not in vec and abs(sum(v*v for v in row)-1)<1e-5
        vec[k]=row
        sizes=meta["tokens"][k]["chunk_sizes"];assert sum(sizes)==meta["tokens"][k]["content_tokens"] and max(sizes)+meta["special_tokens"]<=meta["capacity"]
    ls=get(OUT/"decision_state_manifest.json")["states"]
    ss=ls if stage=="learning" else get(OUT/"test_decision_states.json")["states"]
    for t,st in ss.items():
        ks=[key(x) for x in parts(st)];assert ks==meta["components"][t] and all(k in vec for k in ks)
    states=ls if stage=="learning" else {**ls,**ss}
    mapping={t:[key(x) for x in parts(s)] for t,s in states.items()};ctx=geo["context"]
    cache={}
    def sd(a,b):
        s=tuple(sorted([a,b]))
        if s not in cache:cache[s]=math.fsum((v-w)**2 for v,w in zip(vec[a],vec[b],strict=True))
        return cache[s]
    for t,ks in mapping.items():
        assert ctx[t]==dict(I=ks[0],D=tag(ks))
        for u in ls:
            tt=mapping[u];dist=sd(ks[0],tt[0])
            assert abs(geo["distances"]["I"][ks[0]][tt[0]]-dist)<1e-11
            if states[t]["reached"] and states[u]["reached"]:
                d=.5*dist+.5*sum(sd(a,b) for a,b in zip(ks[1:],tt[1:],strict=True))/3
                assert abs(geo["distances"]["D"][ctx[t]["D"]][ctx[u]["D"]]-d)<1e-11
    return vec

def state_predictions():
    from diagnose_states import training
    tr=training();learn={r["t"] for r in tr}
    obs=get(OUT/"decision_state_manifest.json")["states"];v=get(THREE/"visible_tasks.json")
    splits=get(THREE/"split_manifest.json")["jobs"];gs=ungz(OUT/"learning_geometry.json.gz");cx=gs["context"]
    for name,s in splits.items():
        ts=sorted(set(s["train_games"])&learn);test=s["test_games"]
        assert not {v[t]["game_id"] for t in ts}&{v[t]["game_id"] for t in test}
        assert not {v[t]["visible_sha256"] for t in ts}&{v[t]["visible_sha256"] for t in test}
        res=dispatch(tr,ts,[query(t,1,v[t],cx[t],obs[t]["reached"]) for t in test],cx,gs["distances"],STATE_METHODS)
        p=OUT/"state_diagnostic_predictions"/(name+".json.gz")
        assert fh(p)==get(OUT/"state_diagnostic_freeze.json")[name] and res==ungz(p)
    ss=get(OUT/"test_decision_states.json")["states"];tests=get(OUT/"test_visible_catalog.json")
    assert not {v[t]["game_id"] for t in learn}&{g["game_id"] for g in tests.values()}
    assert not {v[t]["visible_sha256"] for t in learn}&{g["visible_sha256"] for g in tests.values()}
    gs=ungz(OUT/"test_geometry.json.gz");cx=gs["context"]
    res=dispatch(tr,sorted(learn),[query(t,1,tests[t],cx[t],ss[t]["reached"]) for t in sorted(tests)],cx,gs["distances"],STATE_METHODS)
    assert ungz(OUT/"formal_selector_bundle.json.gz")==res
    m=get(OUT/"matched_random_mask.json")
    act=sorted(p["t"] for p in res["predictions"] if any(z["support_count"] for z in p["methods"]["D-Local5"]["scores"]))
    uses=sum(p["methods"]["D-Local5"]["R"][0] is not None for p in res["predictions"])
    assert act==m["supported_reached"] and uses==m["use_count"] and sorted(random.Random(42).sample(act,uses))==m["use"]
    published={p["t"]:p for p in jl(OUT/"dynamic_selection_predictions.jsonl")}
    plan=get(OUT/"formal_execution_plan.json")
    assert plan["mask"]==fh(OUT/"matched_random_mask.json") and plan["selector"]==fh(OUT/"formal_selector_bundle.json.gz") and plan["predictions_sha256"]==fh(OUT/"dynamic_selection_predictions.jsonl")
    for p in res["predictions"]:
        t=p["t"];j=plan["roster"][t];ps=published[t]
        assert {k:v for k,v in ps.items() if k!="chosen"}==p and ps["chosen"]==j["actions"]
        for arm,meth in (("D2","Global"),("D3","I-Local5"),("D4","D-Local5"),("I-Kernel","I-Kernel"),("D-Kernel","D-Kernel")):
            for k in ("F","R"):assert j["actions"][arm+k][0]==p["methods"][meth][k][0]
        hs=tests[t]["candidates"] if p["live"] else []
        nearest=min(hs,key=lambda x:(x["distance"],x["document_rank"],x["non_shortest"],x["content"]))["content"] if hs else None
        rnd=random.Random(seed(42,"D5",tests[t]["visible_sha256"])).choice(sorted(x["content"] for x in hs)) if hs else None
        assert j["actions"]["D1"][0]==nearest and j["actions"]["D5"][0]==rnd
        assert j["actions"]["Matched-R"][0]==(j["actions"]["D4F"][0] if t in m["use"] else None)
        for a,(h,why) in j["actions"].items():
            if a not in ("B0","B2"):
                assert j["aliases"][a]==("H-"+h if h else "static")
