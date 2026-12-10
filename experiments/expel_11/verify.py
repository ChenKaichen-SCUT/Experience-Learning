"""Fresh-checkout verification without a game engine or Qwen. Reconstruct native requests, receipts and all M2 inputs."""
import __future__,argparse,base64,io,re
from collections import Counter
import numpy as np
from threadpoolctl import threadpool_limits
from common11 import *
from continuation_policy import visible
from candidate_generator import messages
from risk_predictor import Risk
from analyze_results import physical,proposal
def audit():
    sys.path.append(str(E[6].parent))
    from native_adapter import portable_parser,canon_function
    from checkpoint import checkpoint
    assert checkpoint(False)==get(OUT/"checkpoint_manifest.json");assert fh(OUT/"new_game_manifest.json")==GAME_SHA
    cp=get(OUT/"formal_evaluation_freeze.json");fs=get(OUT/"outcome_freeze.json")
    for paths in (cp["files"],fs["files"]):
        for k,h in paths.items():assert fh(ROOT/k)==h,k
    assert fs["formal_freeze"]==fh(OUT/"formal_evaluation_freeze.json") and fs["count"]==len(fs["files"])==64
    assert fh(OUT/"model_runtime.json")==cp["runtime_hash"]
    assert not get(E[10]/"formal_evaluation_freeze.json")["eligible"] and all(p.startswith("experiments/expel_11/") for p in git("diff","--name-only",BASE,"HEAD").splitlines())
    wit=get(E[6]/"native_adapter_witness.json");ref=get(OUT/"native_replay_reference.json");assert ref["native_witness"]==fh(E[6]/"native_adapter_witness.json")
    parse=portable_parser(wit);canon=canon_function(wit);scope={"re":re}
    exec(compile(wit["sources"]["world"],"<historical native world>","exec",flags=__future__.annotations.compiler_flag),scope)
    exec(ref["process_observation"],scope)
    for family,m in ref["static"].items():
        f=ROOT/m["source"];assert fh(f)==m["source_file_sha256"];q=unz(f);request=q.get("episode",q)["model_calls"][0]["request"]
        assert request==dict(m["request_config"],messages=[dict(role="user",content=m["instruction_prefix"]+m["source_initial_task"])])
    class ReplayWorld:
        def __init__(self):self.curr_step=1;self.max_steps=20;self.last_action=None;self.terminated=self.truncated=self.reward=False
        def alfworld_run(self,a):
            assert (a,canon(a)[1])==(self.s["official_action"],self.s["dispatched"])
            r=self.s["environment"];return scope["process_observation"](r["observation"]),r["won"],r["done"]
        def is_truncated(self):return self.curr_step>20
        def is_terminated(self):return self.terminated
    game={g["task_id"]:g for g in get(OUT/"new_game_manifest.json")["games"]};reset=unz(E[10]/"new_resets.json.gz")
    diag=get(OUT/"diagnostic_freeze.json");assert diag["outcome_freeze"]==fh(OUT/"outcome_freeze.json") and diag["embedding_archive"]==fh(OUT/"online_embeddings.jsonl.gz") and diag["A_predictions"]==fh(OUT/"A_posthoc_risks.jsonl.gz")
    ar={(r["t"],r["step"]):r for r in stream(OUT/"A_posthoc_risks.jsonl.gz")};risk=Risk(replay=True);forecasts=[];used=set();nbase=0;ncand=0
    def add(b,a,p):
        ref=risk.ref(b,a);used.update(h for h in ref["text"].values() if h is not None)
        if p is not None:forecasts.append((ref,p))
    def msg(s):return dict(role="user",content=s)
    for t,g in game.items():
        cfg=ref["static"][g["task_type"]];static=cfg["instruction_prefix"]+g["official_task"]
        for arm in "AB":
            ep=unz(OUT/"episodes"/arm/(t+".json.gz"));steps=ep["trajectory"];n=len(steps)
            assert ep["first_base_prompt"]==static and ep["initial"]==reset[t] and ep["freeze"]==tag(cp)
            assert ep["game_id"]==g["game_id"] and ep["arm"]==arm and n<=20
            w=ReplayWorld();txt=static;at=0;ss=[]
            cs=ep["base_calls"];nbase+=len(cs)+len(ep["refused_requests"])
            def expected():return dict(cfg["request_config"],messages=[msg(txt)],cache_prompt=at>0)
            for i,s in enumerate(steps,1):
                assert w.curr_step==i and not(w.terminated or w.is_truncated() or ss and ss[-1]["environment"]["done"])
                b=visible(ep["initial"],ss);indices=s["model_call_indices"];assert 1<=len(indices)<=3 and indices==list(range(at+1,at+1+len(indices)))
                thoughts=[];cmd=None;prev=w.last_action
                for j,ix in enumerate(indices):
                    c=cs[at];assert c["request"]==expected() and c["step"]==i and c["response"]["choices"][0]["finish_reason"]!="length"
                    text=c["response"]["choices"][0]["message"]["content"].strip("\n").strip().replace("\n","")
                    mm,kind,extra=parse(text,i,False);last=mm.content;assert (kind,last)==(c["parsed_type"],c["parsed_message"])
                    if kind=="thought":thoughts.append(last)
                    else:cmd=extra["action"];assert j==len(indices)-1
                    prevtxt=txt;txt+="\n"+last;at+=1
                if cmd is None:assert len(indices)==3;cmd="N/A"
                od=canon(cmd)[1];final=cmd
                if arm=="A":
                    q=ar[t,i];assert q["action"]==od and q["input_sha256"]==tag([b,od]) and q["feature_version"]==risk.version
                    add(b,od,q["risk"]);assert not ep["decisions"]
                else:
                    d=ep["decisions"][i-1];compact={k:v for k,v in d.items() if k!="ready_file_sha256"}
                    assert sha((json.dumps(compact,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode())==d["ready_file_sha256"]
                    assert (d["visible_state_before"],d["original_action"],d["original_dispatched_action"])==(b,cmd,od) and d["original_input_sha256"]==tag([b,od])
                    assert d["risk_model_sha256"]==RISK_SHA and d["feature_version"]==risk.version
                    staged=[msg(prevtxt),msg(last)];assert d["original_staged_history_sha256"]==tag(staged)
                    p0=d["original_risk"];p1=d["alternative_risk"];add(b,od,p0);trigger=p0 is not None and p0>=.5
                    assert trigger==d["intervention_triggered"] and (d["alternative"] is not None)==trigger
                    a=d["alternative"];valid=False
                    if a is not None and a.get("request"):
                        ncand+=1;req=dict(cfg["request_config"],messages=messages(static,b,cmd,thoughts),cache_prompt=False)
                        assert a["request"]==req and tag(req)==a["request_sha256"]
                        rec=a["receipt"];body=rec.get("response");assert tag(body)==a["response_sha256"]
                        if body is not None and body["choices"][0]["finish_reason"]!="length":
                            text=body["choices"][0]["message"]["content"]
                            _,ak,other=parse(text.strip("\n").strip().replace("\n",""),i,False) if isinstance(text,str) else (None,None,{})
                            parsed=other.get("action") if ak=="action" else None;dis=canon(parsed)[1] if parsed else None
                            assert a["parsed"]==parsed and a["dispatch"]==dis;valid=bool(dis and dis!=od)
                            assert valid==a["usable"]
                        if a["usable"]:
                            add(b,a["dispatch"],p1)
                            if p1 is not None:assert d["alternative_input_sha256"]==tag([b,a["dispatch"]])
                    acc=bool(valid and p1 is not None and p1<.5 and p0-p1>=.2)
                    assert d["replacement_accepted"]==acc
                    if p1 is not None:assert d["risk_reduction"]==p0-p1
                    if acc:
                        final=a["parsed"];new=msg("> "+canon(final)[1])
                        if kind=="action":staged[-1]=new;txt=prevtxt+"\n"+new["content"]
                        else:staged.append(new);txt+="\n"+new["content"]
                    assert tag(staged)==d["final_staged_history_sha256"] and canon(final)==(d["final_official_action"],d["final_dispatched_action"])
                    if not acc:assert tag(staged)==d["original_staged_history_sha256"]
                w.s=s;display,_,_,_,_=scope["step"](w,final)
                if final=="N/A" and len(indices)>2:display="You are thinking too many times without taking action."
                assert display==s["actor_feedback"] and s["repeated_official_action"]==(prev==w.last_action)
                txt+="\n"+display;ss.append(s)
            # A native capacity stop may occur after real thoughts but before dispatch.
            while at<len(cs):
                c=cs[at];assert c["request"]==expected() and ep["native_capacity_receipt"]
                if c["parsed_type"]!="native_context_exhausted":assert c["parsed_type"]=="thought";txt+="\n"+c["parsed_message"]
                at+=1
            for denied in ep["refused_requests"]:assert denied["request"]==expected() and denied["receipt"]["input_tokens"]>=40960
            won=bool((ss[-1]["environment"] if ss else ep["initial"])["won"]);assert won==ep["success"]==bool(w.reward)
            why="environment_won" if won else "native_context_exhausted" if ep["native_capacity_receipt"] else "repeated_action" if ss and ss[-1]["repeated_official_action"] else "max_steps" if w.is_truncated() else "environment_done"
            assert why==ep["termination_reason"]
            events=ep["physical"];assert [(q["step"],q["command"],q["sha256"]) for q in events if q["kind"]=="action"]==[(s["step"],s["dispatched"],tag(s["environment"])) for s in ss]
            assert len([q for q in events if q["kind"]=="reset" and q["purpose"]=="start"])==1
    with threadpool_limits(4):
        error=0.
        for i in range(0,len(forecasts),256):
            batch=forecasts[i:i+256];vals=risk.batch([q[0] for q in batch]);error=max(error,max(abs(float(v)-q[1]) for q,v in zip(batch,vals,strict=True)))
    assert error<=1e-7
    nv=0;nc=0
    for v in stream(OUT/"online_embeddings.jsonl.gz"):
        m=v["metadata"];assert v["key"] in used and sum(m["chunk_sizes"])==m["content_tokens"] and max(m["chunk_sizes"])<=382
        nv+=1;nc+=len(m["chunk_sizes"])
    independent=get(OUT/"native_encoding_audit.json")
    assert independent["unique_texts"]==nv==diag["new_vectors"] and independent["verified_native_chunks"]==nc and independent["embedding_archive"]==diag["embedding_archive"]
    assert independent["max_abs_vector_error"]<2e-6 and diag["diagnostic_script"]==fh(HERE/"diagnose_A.py")
    return dict(real_paths=64,verified_base_logical_requests=nbase,candidate_requests=ncand,recomputed_predictions=len(forecasts),max_prediction_error=error)
def stats():
    from analyze_results import build
    from costs import compute
    from casebook import select
    tasks,episodes,rows,forks,ints,cal,m=build()
    assert rows==lines(OUT/"decision_trace.jsonl.gz") and episodes==lines(OUT/"execution_episodes.jsonl") and forks==lines(OUT/"first_divergence_evidence.jsonl")
    assert csvrows(OUT/"task_comparison.csv")==[{k:"" if v is None else str(v) for k,v in t.items()} for t in tasks]
    for n,q in [("intervention_statistics",ints),("risk_calibration",cal),("metrics_summary",m),("cost_summary",compute()),("casebook",select())]:assert get(OUT/(n+".json"))==q,n
def main(full):
    d=audit();stats()
    if full:
        from regression import run
        r,_=run();assert r==get(OUT/"predictor_regression.json")
    seal=get(OUT/"release_manifest.json")
    assert {rel(p) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}==set(seal["files"])
    for n,h in seal["files"].items():assert fh(ROOT/n)==h,n
    for stage in seal["stages"]:
        for n in stage["unchanged_files"]:assert git("rev-parse",stage["commit"]+":"+n)==git("hash-object",str(ROOT/n))
    for a,b in zip(seal["stages"],seal["stages"][1:]):git("merge-base","--is-ancestor",a["commit"],b["commit"])
    print("Verified",json.dumps(d),"paired outcomes, first divergences, selection, costs and release.",flush=True)
if __name__=="__main__":main("--full" in sys.argv)
