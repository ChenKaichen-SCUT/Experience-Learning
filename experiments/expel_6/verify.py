"""Read-only reconstruction of learning, native dispatches, retrieved evidence and paired effects."""
import importlib.util
import math
import subprocess
import tempfile
from common6 import *
from decision_memory import document,question,key,unpack,rank
from native_adapter import canon_function,portable_parser
from learn_decision_experiences import learning_request,resolve
from review_action import request as review_request,decide
from evaluate_decisions import context
def sibling(n):
    spec=importlib.util.spec_from_file_location("six_"+n,HERE/(n+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def inventory():
    return dict(start=START,source={p.name:fh(p) for p in HERE.iterdir() if p.is_file()},outputs={p.relative_to(OUT).as_posix():fh(p) for p in OUT.rglob("*") if p.is_file() and p!=OUT/"release_manifest.json"})
def same(a,b):
    if isinstance(a,dict):return {str(k) for k in a}==set(b) and all(same(v,b[str(k)]) for k,v in a.items())
    if isinstance(a,list):return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    if isinstance(a,float):return math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-10)
    return a==b
def response(x):
    u=x["usage"];assert u["prompt_tokens"]+u["completion_tokens"]==u["total_tokens"] and u["prompt_tokens"]>0 and u["completion_tokens"]>=0
    assert len(x["choices"])==1
    return x["choices"][0]["message"]["content"]
def boundary(e):
    b=e.get("response")
    if b:return b["choices"][0]["finish_reason"]=="length" and b["usage"]["total_tokens"]>=40959
    return e.get("input_tokens",0)>=40960 and "context" in e.get("error","").lower() and "400" in e["error"]
def call(x):
    e=x["receipt"];assert e["request_sha256"]==tag(x["request"])
    b=e.get("response");fault=x["fault"]
    if b:
        assert response(b)==x["model_output"] and e["seconds"]>=0
        assert (b["choices"][0]["finish_reason"]=="length")==bool(fault=="native_context_exhausted")
    else:assert x["model_output"] is None and fault in ("native_context_exhausted","transport_error","interrupted_unreceipted")
    if fault=="native_context_exhausted":assert boundary(e)
def vector(v,cap,special):
    f=unpack(v["vector_base64"]);parts=v["tokens"]["chunk_sizes"];n=v["tokens"]["content_tokens"];limit=cap-special
    assert parts==([min(limit,n-i) for i in range(0,n,limit)] or [0])
    assert len(v["tokens"]["token_ids_sha256"])==64 and abs(math.fsum(x*x for x in f)-1)<2e-6
    return f
def frozen():
    from prepare_decision_contrasts import make
    catalog,manifest=make();sel=manifest["selected"];assert catalog==jl(OUT/"decision_contrast_catalog.jsonl") and manifest==get(OUT/"learning_manifest.json")
    pilot=sibling("prepare_pilot").build();assert pilot==get(OUT/"pilot_manifest.json")
    ff=get(OUT/"formal_freeze.json");lf=get(OUT/"learning_freeze.json");bf=get(OUT/"bank_freeze.json")
    assert lf["base"]==ff["base"]==START and lf["baseline_rules"]==ff["rules"]==fh(ONE/"final_rules_p1.json")
    for f in (lf,ff):assert all(fh(HERE/k)==h for k,h in f["code"].items())
    assert all(fh(OUT/k)==h for k,h in lf["data"].items())
    assert ff["protocol"]==fh(HERE/"PROTOCOL.zh.md") and ff["runtime_config"]==lf["runtime_config"]==get(OUT/"model_runtime.json")==get(E4/"model_runtime.json")
    for k,n in dict(index="decision_index.json.gz",bank="decision_experience_bank.jsonl",bank_freeze="bank_freeze.json",test="pilot_manifest.json",witness="native_adapter_witness.json").items():assert ff[k]==fh(OUT/n)
    for k,n in dict(catalog="decision_contrast_catalog.jsonl",manifest="learning_manifest.json",trace="decision_learning_trace.jsonl",bank="decision_experience_bank.jsonl",learning_design="learning_freeze.json",runtime="model_runtime.json").items():assert bf[k]==fh(OUT/n)
    assert lf["runtime"]==bf["runtime"] and bf["prompt"]==fh(HERE/"learn_prompt.txt")
    # The original learner opened the canonical JSONL. Its nested key order is part of the HTTP text.
    trace=jl(OUT/"decision_learning_trace.jsonl");bank=jl(OUT/"decision_experience_bank.jsonl");cd={c["contrast_id"]:c for c in jl(OUT/"decision_contrast_catalog.jsonl")}
    assert len({e["experience_id"] for e in bank})==len(sel) and not ({cd[k]["source_game_id"] for k in sel}&{g["game_id"] for g in pilot["selected"]})
    for c,t,e in zip((cd[k] for k in sel),trace,bank,strict=True):
        assert t["contrast_id"]==c["contrast_id"]==e["contrast_id"] and t["experience_id"]==e["experience_id"] and t["status"]==e["status"]
        call(t);assert t["request"]==learning_request(c) and resolve(c,t)==e
    w=get(OUT/"native_adapter_witness.json");official=get(ZERO/"environment_info.json")["official_source_sha256"]
    assert w["baseline_dispatch_file"]==fh(ZERO.parent/"evaluate.py") and all(official[k]==v for k,v in w["pinned_upstream_sha256"].items())
    idx=ungz(OUT/"decision_index.json.gz");emb=get(ZERO/"environment_info.json")["embedding"]
    assert idx["revision"]==emb["revision"] and idx["capacity"]==emb["max_sequence_length"]==384 and idx["special"]==2
    assert idx["bank_sha256"]==ff["bank"] and idx["documents"]=={e["experience_id"]:document(e) for e in bank}
    assert set(idx["vectors"])=={key(t) for t in idx["documents"].values()}
    lookup={i:vector(idx["vectors"][key(t)],idx["capacity"],idx["special"]) for i,t in idx["documents"].items()}
    print("Verified",len(catalog),"distinct source decision contrasts and",len(bank),"one-pass learning records with their original factual evidence.",flush=True)
    return ff,pilot,bank,idx,lookup,w
def live(z,g,a,ff,bank,idx,lookup,w):
    from shared4 import content
    from expel_paths import game_task
    parser=portable_parser(w);canon=canon_function(w);arm=z["arm"];opening,sep,goal=game_task(z["initial"]).rpartition("\n\n");assert sep
    first=(a["model_calls"] or a["refused_requests"])[0]["request"];base=first["messages"][0]["content"]
    manual="\n".join(f"{i}. {r[0]}" for i,r in enumerate(get(ONE/"final_rules_p1.json")["rules"],1));ex=content()
    demos=[ex[f"static/{g['task_type']}/{i}"] for i in range(2)]
    assert z["P1"]==manual and z["static_demonstrations"]==demos and manual in base and "\n\n".join(demos) in base
    assert z["initial"]==a["initial"] and tag(z["initial"])==g["reset_sha256"] and z["game_id"]==g["game_id"] and z["freeze"]==tag(ff)
    steps=z["trajectory"];rs=z["reviews"];cs=z["actor_calls"];refs=z["actor_refusals"];assert len(rs)==len(steps)<=20
    def actrequest(c,k):
        assert c["request"]==dict(req([dict(role="user",content=base)]),cache_prompt=(k>0),stop=["\n","\n\n"])
    def parse(c,n):
        output=response(c["response"]);msg,kind,other=parser(output.strip("\n").strip().replace("\n",""),n,False)
        assert c["parsed_type"]==kind and c["parsed_message"]==msg.content and c["response"]["choices"][0]["finish_reason"]!="length"
        return msg.content,kind,other
    j=0
    for i,(s,r) in enumerate(zip(steps,rs,strict=True)):
        n=i+1;assert r["step"]==s["step"]==n and r["arm"]==arm and r["t"]==g["task_id"]
        indices=s["model_call_indices"];assert 1<=len(indices)<=3 and indices==list(range(j+1,j+len(indices)+1))
        thoughts=[];hashes=[]
        for k,number in enumerate(indices):
            c=cs[j];assert c["step"]==n;actrequest(c,j);j+=1;hashes.append(tag(c["request"]));msg,kind,other=parse(c,n)
            if kind=="thought":thoughts.append(msg);base+="\n"+msg
            else:assert k==len(indices)-1
        assert r["base_call_hashes"]==hashes and r["proposal_message_type"]==kind
        if kind=="thought":assert len(thoughts)==3
        proposal=other["action"] if kind=="action" else "N/A"
        state=context(goal,opening,steps[:i],rs[:i],thoughts,proposal);assert r["state"]==state
        hist=[]
        if arm=="C":
            m=r["retrieval"];q=question(state);assert q==m["query"] and key(q)==m["vector"]["text_sha256"]
            hits=rank(vector(m["vector"],idx["capacity"],idx["special"]),lookup)
            assert hits==m["hits"] and len({h["experience_id"] for h in hits})==3
            hist=[bank[h["experience_id"]] for h in hits]
        else:assert arm=="B" and r["retrieval"] is None
        ids=[e["experience_id"] for e in hist];assert r["retrieved_ids"]==ids
        review=r["call"];call(review);assert review["request"]==review_request(state,manual,demos,hist)
        d=decide(review,proposal,ids,parser,n);assert d==r["decision"]
        final=d["final_action"];actual,wire=canon(final);proposed=canon(proposal)[1]
        assert (r["final_official_action"],r["final_dispatch_spelling"],r["proposed_dispatch_spelling"])==(actual,wire,proposed)
        assert s["official_action"]==actual and s["dispatched"]==wire and r["changed_action"]==(proposed!=wire)
        staged=msg if kind=="action" and not d["replace"] else "> "+final
        assert r["staged_last_message"]==staged
        env=s["environment"];rep=i>0 and steps[i-1]["official_action"]==actual
        assert s["repeated_official_action"]==rep
        # Published baseline formatting, separate from the experience mechanism.
        visible=env["observation"]
        if visible.startswith("You arrive at loc "):visible=visible[visible.find(". ")+2:]
        visible=visible.replace(" In it, you see nothing.","").replace(", you see nothing","")
        if env["won"]:visible="Task is SOLVED."
        if len(thoughts)==3 and final=="N/A":visible="You are thinking too many times without taking action."
        assert s["actor_feedback"]==visible,(z["t"],arm,n,"visible feedback")
        base+="\n"+staged+"\n"+s["actor_feedback"]
        assert i==len(steps)-1 or not (rep or env["won"] or env["done"])
    remaining=len(cs)-j;err=z["native_capacity_receipt"]
    if err:
        assert z["termination_reason"]=="native_context_exhausted" and boundary(err) and tag((refs or cs)[-1]["request"])==err["request_sha256"]
        for c in cs[j:]:
            actrequest(c,j);j+=1;assert c["step"]==len(steps)+1
            if c["parsed_type"]=="native_context_exhausted":assert c["response"]==err["response"] and j==len(cs)
            else:
                msg,kind,_=parse(c,len(steps)+1);assert kind=="thought";base+="\n"+msg
        if refs:assert len(refs)==1 and refs[0]["receipt"]==err;actrequest(refs[0],j)
    else:
        assert remaining==0 and not refs
        last=steps[-1];reason="environment_won" if last["environment"]["won"] else "repeated_action" if last["repeated_official_action"] else "max_steps" if len(steps)==20 else "environment_done"
        assert z["termination_reason"]==reason and (reason!="environment_done" or last["environment"]["done"])
    assert z["success"]==(steps[-1]["environment"] if steps else z["initial"])["won"]
    assert z["actor_cost"]==costs(cs,refs) and z["review_cost"]==total(usage(r["call"]) for r in rs)
    events=z["physical_events"];assert events[0]==dict(kind="reset",purpose="start",hash=tag(z["initial"]))
    count=pos=0
    for e in events[1:]:
        if e["kind"]=="reset":
            assert e["purpose"]=="restore" and e["hash"]==g["reset_sha256"];pos=0;continue
        assert pos<len(steps);s=steps[pos];r=rs[pos];pos+=1
        assert e["step"]==pos and (e["command"],e["reply_sha256"])==(s["dispatched"],tag(s["environment"]))
        if e["kind"]=="actual_action":
            count+=1;assert count==pos and e["ready_sha256"]==tag(r)
        else:assert e["kind"]=="restore_action" and pos<=count
    assert count==len(steps)
def verify(full):
    assert inventory()==get(OUT/"release_manifest.json")
    subprocess.run([sys.executable,"-E","-u",str(E5.parent/"verify.py"),*(["--full-stats"] if full else [])],cwd=ROOT,check=True)
    ff,ro,bank,idx,lookup,w=frozen();bank={e["experience_id"]:e for e in bank};ana=sibling("analyze_results");aa=ana.load_A()
    from verify_evidence import receipt
    roster={g["task_id"]+".json.gz" for g in ro["selected"]}
    assert len(roster)==32 and {p.name for p in (OUT/"episodes").iterdir()}=={"B","C"}
    for arm in "BC":assert {p.name for p in (OUT/"episodes"/arm).iterdir()}==roster
    qvec={}
    for g in ro["selected"]:
        t=g["task_id"];a=aa[t][0];static=[f"static/{g['task_type']}/{i}" for i in range(2)]
        receipt(a,static,static)
        for arm in "BC":
            z=ungz(OUT/"episodes"/arm/(t+".json.gz"));assert z["arm"]==arm and z["t"]==t
            live(z,g,a,ff,bank,idx,lookup,w)
            if arm=="C":
                for r in z["reviews"]:
                    v=r["retrieval"]["vector"];h=v["text_sha256"];entry={k:v[k] for k in ("tokens","vector_base64")}
                    assert qvec.setdefault(h,entry)==entry
    qa=get(OUT/"embedding_replay.json")
    assert qa==dict(encoder_revision=idx["revision"],bank_index_sha256=ff["index"],bank_texts=len(idx["vectors"]),unique_queries=len(qvec),query_vectors_sha256=tag(qvec),comparison="exact token metadata and float32 bytes",extra_Qwen_calls=0,extra_environment_steps=0)
    rows,flat,eps,difs,m,c=ana.analyze(write=False)
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"r.csv";csvout(p,rows);assert fh(p)==fh(OUT/"task_comparison.csv")
    for n,x in (("decision_review_trace",flat),("evaluation_episodes",eps),("first_divergences",difs)):assert x==jl(OUT/(n+".jsonl"))
    assert sibling("case_evidence").build()==jl(OUT/"first_decision_evidence.jsonl")
    assert sibling("audit_afterwards").build()==get(OUT/"posthoc_audit.json")
    assert same(m,get(OUT/"metrics_summary.json")) and same(c,get(OUT/"cost_summary.json"))
    for a,b in (("B","A"),("C","B"),("C","A")):
        d=m["paired"][a+"-"+b];up=sum(r[a]>r[b] for r in rows);down=sum(r[a]<r[b] for r in rows);n=up+down
        exact=min(1.,2*sum(math.comb(n,k) for k in range(min(up,down)+1))/2**n)
        assert d["net"]==up-down and d["mcnemar_exact"]==exact and d["more_successful_games"]==up and d["less_successful_games"]==down
    assert m["advance"]==(min(m["paired"]["C-A"]["net"],m["paired"]["C-B"]["net"])>=4 and sum((r["A"],r["B"],r["C"])==(0,0,1) for r in rows)>=2)
    assert (OUT/"EXPEL_6_REPORT.md").read_bytes()==sibling("report6").render().encode()
    print("Verified 32 archived A and 64 live paths, all",len(flat),"pre-dispatch reviews, staged histories, native parser, physical actions, nearest three, paired bootstrap, exact McNemar, gate and costs.",flush=True)
if __name__=="__main__":
    if sys.argv[1:]==["seal"]:put(OUT/"release_manifest.json",inventory())
    else:verify("--full-stats" in sys.argv)
