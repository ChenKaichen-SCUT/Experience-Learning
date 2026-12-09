"""Formal freeze -> prefix-only execution -> frozen decisions/mask -> real single suffix per exact condition."""
from collections import Counter
import random
import sys
import time

from shared4 import HERE,ONE,OUT,THREE,TWO,WORK,add_event,configure,content,costs,dumpjl,fh,fix,get,gz,jl,put,seed,tag,ungz
from matching4 import STATE_METHODS,dispatch,query
from prepare_decision_states import summarize
from diagnose_states import training
from world4 import worker
from branch4 import run,request,CheckedActor,World,match

ARMS=("B0","B1","B2","D1","D2F","D2R","D3F","D3R","D4F","D4R","D5","I-KernelF","I-KernelR","D-KernelF","D-KernelR","Matched-R")
CODE=("shared4.py","world4.py","branch4.py","dynamic_selector.py","matching4.py","state_context_encoder.py","evaluate_dynamic.py",
      "prepare_decision_states.py","diagnose_states.py","independent4.py","retrieval4.py","design.json")
DATA=("state_feedback.jsonl","prefix_verification.jsonl","collection_freeze.json","state_diagnostic_freeze.json","state_diagnostics.json",
      "learning_encoding.json","learning_geometry.json.gz","independent_test_manifest.json","independent_resets.json","test_visible_catalog.json")

def formal_signature():
    rec=dict(code={p:fh(HERE/p) for p in CODE},inputs={p:fh(OUT/p) for p in DATA},model=fh(TWO/"model_runtime.json"),rules=fh(ONE/"final_rules_p1.json"),arms=list(ARMS))
    fix(OUT/"formal_freeze.json",rec)
    return tag(rec)

def refs(games=None):
    games=get(OUT/"independent_test_manifest.json")["games"] if games is None else games
    return {g["task_id"]:g for g in games}

def prefixes():
    sig=formal_signature();games=refs();v=get(OUT/"test_visible_catalog.json");ro=get(OUT/"independent_resets.json")
    states={}; model=configure()
    with model.serving():
        assert get(OUT/"model_runtime.json")==get(TWO/"model_runtime.json")
        for split in sorted({g["split"] for g in games.values()}):
            with worker(split,"formal-prefix-"+split) as w:
                for t,g in games.items():
                    if g["split"]!=split: continue
                    path=OUT/"test_prefixes"/(t+".json.gz")
                    if not path.exists():
                        _,r=run(w,g,g["reset_sha256"],v[t]["static"],"formal-prefix","B1-prefix",sig,only_prefix=True)
                        match(ro[t],r["initial"],"formal reset")
                        gz(path,r)
                    r=ungz(path);assert r["freeze_id"]==sig
                    ref=dict(file=path.relative_to(OUT).as_posix(),episode_sha256=tag(r))
                    st,core=summarize(r,v[t],ref);states[t]=st
                    print("formal prefix",t,st["reason"],flush=True)
    fix(OUT/"test_decision_states.json",dict(states=states,formal_signature=sig))

def initial_request(g,initial,ids,rules):
    texts=content()
    static=[f"static/{g['task_type']}/{k}" for k in range(2)]
    arm="E0" if not rules else ("E2" if ids==static else "E3")
    actor=CheckedActor(World(None),WORK,g,initial,arm,get(ONE/"final_rules_p1.json")["rules"],[texts[h] for h in ids])
    return request(actor)

def decisions():
    tic=time.perf_counter();sig=formal_signature(); games=refs(); ss=get(OUT/"test_decision_states.json")["states"];v=get(OUT/"test_visible_catalog.json")
    geom=ungz(OUT/"test_geometry.json.gz");ctx=geom["context"];tr=training()
    qs=[query(t,1,v[t],ctx[t],ss[t]["reached"]) for t in sorted(ss)]
    score_start=time.perf_counter()
    res=dispatch(tr,sorted(r["t"] for r in tr),qs,ctx,geom["distances"],STATE_METHODS)
    scoring_seconds=time.perf_counter()-score_start
    gz(OUT/"formal_selector_bundle.json.gz",res)
    ps=res["predictions"];active=[]
    for p in ps:
        m=p["methods"]["D-Local5"]
        if any(z["support_count"] for z in m["scores"]):active.append(p["t"])
    n=sum(p["methods"]["D-Local5"]["R"][0] is not None for p in ps)
    used=sorted(random.Random(42).sample(sorted(active),n)); mask=set(used)
    fix(OUT/"matched_random_mask.json",dict(seed=42,supported_reached=sorted(active),use=used,refuse=sorted(set(active)-mask),use_count=n,
        provenance="Frozen D4F identities and D4R count only. Published before formal suffix outcomes."))
    roster={}; alltext=content()
    for p in ps:
        t=p["t"];g=games[t];catalog=v[t];s=ss[t]; methods=p["methods"]
        chosen={"B1":[None,"static"],"B0":[None,"no_learning"],"B2":[None,"native_full"]}
        hs=catalog["candidates"] if s["reached"] else []
        nearest=min(hs,key=lambda z:(z["distance"],z["document_rank"],z["non_shortest"],z["content"]))["content"] if hs else None
        random_h=random.Random(seed(42,"D5",catalog["visible_sha256"])).choice(sorted(x["content"] for x in hs)) if hs else None
        void="empty" if s["reached"] else "terminated_before_decision"
        chosen.update(D1=[nearest,"history" if hs else void],D5=[random_h,"history" if hs else void])
        for arm,m in (("D2","Global"),("D3","I-Local5"),("D4","D-Local5"),("I-Kernel","I-Kernel"),("D-Kernel","D-Kernel")):
            for k in ("F","R"):
                chosen[arm+k]=methods[m][k] if s["reached"] else [None,void]
        chosen["Matched-R"]=[chosen["D4F"][0],"history"] if t in mask else [None,"matched_refuse" if t in active else (void if not hs else "unknown")]
        assert set(chosen)==set(ARMS)
        prefix=ungz(OUT/"test_prefixes"/(t+".json.gz"))
        first=(prefix["model_calls"] or prefix["refused_requests"])[0]["request"]
        assert first==initial_request(g,prefix["initial"],catalog["static"],True)
        jobs={}; aliases={}
        def register(key,kind,ids,before,req):
            rec=dict(kind=kind,ids=ids,request_sha256=tag(req),prefix_sha256=before,reset_sha256=tag(prefix["initial"]),formal_freeze=sig)
            if key in jobs: assert rec==jobs[key]
            jobs[key]=rec
            return key
        b=register("static","static_suffix" if s["reached"] else "terminal_prefix",catalog["static"],s["prefix_sha256"],
                   prefix["next_static_request"] if s["reached"] else first)
        for a,(h,why) in chosen.items():
            if a in ("B0","B2"):
                ids=catalog["full_ids"] if a=="B2" else catalog["static"]
                req=initial_request(g,prefix["initial"],ids,a=="B2")
                aliases[a]=b if req==first else register(a,"whole",ids,None,req)
            elif not h:aliases[a]=b
            else:
                req=dict(prefix["next_static_request"],messages=[dict(m) for m in prefix["next_static_request"]["messages"]])
                old=alltext[catalog["static"][0]]
                assert req["messages"][0]["content"].count(old)==1
                req["messages"][0]["content"]=req["messages"][0]["content"].replace(old,alltext[h],1)
                aliases[a]=register("H-"+h,"history_suffix",[h,catalog["static"][1]],s["prefix_sha256"],req)
        roster[t]=dict(actions=chosen,aliases=aliases,jobs=jobs)
    dumpjl(OUT/"dynamic_selection_predictions.jsonl",[dict(**p,chosen=roster[p["t"]]["actions"]) for p in ps])
    fix(OUT/"formal_execution_plan.json",dict(roster=roster,freeze=sig,selector=fh(OUT/"formal_selector_bundle.json.gz"),mask=fh(OUT/"matched_random_mask.json"),
        predictions_sha256=fh(OUT/"dynamic_selection_predictions.jsonl"),test_geometry_sha256=fh(OUT/"test_geometry.json.gz")))
    put(OUT/"formal_selection_timing.json",dict(seconds=time.perf_counter()-tic,isolated_policy_seconds=scoring_seconds,
        scope="Isolated scoring includes packet transport and process startup; total also includes sealed cohort randomization and full request/alias construction."))
    print("Frozen all formal choices",len(ps),"supported",len(active),"matched use",n,"jobs",sum(len(z["jobs"]) for z in roster.values()),flush=True)

def execute():
    sig=formal_signature(); plan=get(OUT/"formal_execution_plan.json")
    assert plan["freeze"]==sig and plan["predictions_sha256"]==fh(OUT/"dynamic_selection_predictions.jsonl") and plan["mask"]==fh(OUT/"matched_random_mask.json") and plan["selector"]==fh(OUT/"formal_selector_bundle.json.gz")
    games=refs();v=get(OUT/"test_visible_catalog.json");ss=get(OUT/"test_decision_states.json")["states"]
    model=configure(); index=[]; proofs=[]
    with model.serving():
        assert get(OUT/"model_runtime.json")==get(TWO/"model_runtime.json")
        for split in sorted({g["split"] for g in games.values()}):
            with worker(split,"formal-run-"+split) as w:
                for t,g in games.items():
                    if g["split"]!=split:continue
                    prefix_path=OUT/"test_prefixes"/(t+".json.gz");prefix=ungz(prefix_path)
                    st,core=summarize(prefix,v[t],dict(file=prefix_path.relative_to(OUT).as_posix(),episode_sha256=tag(prefix)))
                    assert st==ss[t]
                    j=plan["roster"][t]
                    for label,job in sorted(j["jobs"].items()):
                        kind=job["kind"]; path=OUT/"formal_episodes"/t/(label+".json.gz")
                        if kind=="terminal_prefix":
                            r=prefix;proof=None;path=prefix_path
                        elif path.exists():
                            saved=ungz(path);r=saved["episode"];proof=saved["proof"]
                        else:
                            if kind=="whole":
                                proof,r=run(w,g,g["reset_sha256"],job["ids"],"formal-run",label,sig,rules=(label!="B0"))
                            else:
                                h=job["ids"][0] if kind=="history_suffix" else None
                                proof,r=run(w,g,g["reset_sha256"],v[t]["static"],"formal-run",label,sig,prefix=core,history=h)
                            gz(path,dict(proof=proof,episode=r))
                        assert r["freeze_id"]==sig and r["success"]==(r["trajectory"][-1]["environment"] if r["trajectory"] else r["initial"])["won"]
                        if kind=="whole" or kind=="terminal_prefix":
                            req=(r["model_calls"] or r["refused_requests"])[0]["request"]
                        else:
                            assert proof["ok"] and proof["prefix_sha256"]==job["prefix_sha256"] and proof["branch_request_sha256"]==job["request_sha256"]
                            req=(r["model_calls"][r["prefix_calls"]:] or r["refused_requests"])[0]["request"]
                            proofs.append(dict(t=t,condition=label,**proof))
                        assert tag(req)==job["request_sha256"]
                        index.append(dict(t=t,condition=label,kind=kind,arms=sorted(a for a,x in j["aliases"].items() if x==label),
                            file=path.relative_to(OUT).as_posix(),episode_sha256=tag(r),success=int(r["success"]),ending=r["termination_reason"],
                            path_cost=r["path_cost"],new_cost=r["new_cost"] if kind!="terminal_prefix" else costs([]),env_steps=r["env_steps"],
                            new_env_steps=r["new_env_steps"] if kind!="terminal_prefix" else 0))
                    print("formal outcomes",t,"jobs",len(index),flush=True)
    dumpjl(OUT/"dynamic_evaluation_episodes.jsonl",index);dumpjl(OUT/"formal_prefix_verification.jsonl",proofs)
    for k in ("formal-prefix","formal-run"):
        dumpjl(OUT/(k+"_events.jsonl"),jl(WORK/(k+"_events.jsonl")))

if __name__=="__main__":
    {"freeze":formal_signature,"prefix":prefixes,"predict":decisions,"execute":execute}[sys.argv[1]]()
