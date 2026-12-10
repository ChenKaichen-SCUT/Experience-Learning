"""Physical vs logical inference; never count a replayed reply as a new model call."""
from collections import Counter,defaultdict
from common11 import *
def empty():return dict(requests=0,responses=0,input_tokens=0,output_tokens=0,refused_input_tokens=0,seconds=0.)
def count(c,body,secs=0.,denied=0):
    c["requests"]+=1;c["seconds"]+=secs or 0.
    if body is None:c["refused_input_tokens"]+=denied or 0
    else:
        c["responses"]+=1;c["input_tokens"]+=body["usage"]["prompt_tokens"];c["output_tokens"]+=body["usage"]["completion_tokens"]
def compute():
    by={};distinct={};physical=empty();logical=empty();extra=empty();env=Counter();post=lines(OUT/"A_posthoc_risks.jsonl.gz")
    for k in "AB":
        log=empty();act=empty();alt=empty();cc=Counter();elapsed=0.;env_sec=0.;score_t=0.;scored=0;cache=0;paths=0
        for f in sorted((OUT/"episodes"/k).glob("*.gz")):
            z=unz(f);paths+=1;elapsed+=z["wall_seconds"]
            for v in z["physical"]:
                kind=v["kind"];name=("reset_"+v["purpose"] if kind=="reset" else "actual_action" if kind=="action" else kind)
                cc[name]+=1;env[name]+=1
            env_sec+=sum(s["environment_seconds"] for s in z["trajectory"])
            rs=[(c["request"],c["response"],c["seconds"],0) for c in z["base_calls"]]+[(c["request"],None,c["receipt"]["seconds"],c["receipt"].get("input_tokens",0)) for c in z["refused_requests"]]
            for tr,(req,resp,seconds,denied) in zip(z["transport"],rs,strict=True):
                sig=tr["receipt_key"];assert tag(req)==tr["request_sha256"]
                for c in (log,logical):count(c,resp,seconds,denied)
                val=(tag(req),tag(resp),tr["first_caller"])
                if sig in distinct:
                    assert distinct[sig]==val;cache+=1
                else:
                    assert tr["first_caller"]["arm"]==k and tr["first_caller"]["index"]==tr["index"];distinct[sig]=val
                    for c in (act,physical):count(c,resp,seconds,denied)
            for d in z["decisions"]:
                score_t+=d["risk_scoring_seconds"];scored+=1+int(d["alternative"] is not None and bool(d["alternative"].get("usable")))
                a=d["alternative"]
                if a is not None and a.get("request"):
                    c=a["receipt"]
                    for counter in (alt,extra):count(counter,c.get("response"),c.get("seconds",0),c.get("input_tokens",0))
        if k=="A":score_t=sum(q["seconds"] for q in post);scored=len(post)
        by[k]=dict(paths=paths,logical_base=log,new_physical_base=act,identical_base_reply_reuses=cache,new_candidate=alt,physical_environment=dict(cc),
            risk_score_attempts=scored,risk_scoring_seconds_including_new_encoding=score_t,summed_episode_wall_seconds=elapsed,measured_action_seconds=env_sec)
    events=lines(OUT/"encoding_events.jsonl");ph=defaultdict(lambda:dict(texts=0,batches=0,seconds=0.))
    for e in events:
        q=ph[e["phase"]];q["batches"]+=1;q["texts"]+=len(e["keys"]);q["seconds"]+=e["seconds"]
    epochs=lines(OUT/"collection_runs.jsonl")
    return dict(arms=by,logical_base_calls=logical,new_base_calls=physical,new_candidate_calls=extra,total_physical_Qwen_requests=physical["requests"]+extra["requests"],separate_native_encoding_QA=get(OUT/"native_encoding_audit.json") if (OUT/"native_encoding_audit.json").exists() else None,
        total_physical_input_tokens=physical["input_tokens"]+extra["input_tokens"],total_physical_output_tokens=physical["output_tokens"]+extra["output_tokens"],
        environment=dict(env),technical_replay_actions=env["technical_replay"],technical_restore_resets=env["reset_technical_restore"],historical_rescreen_resets=0,
        new_MPNet_by_phase=dict(ph),MPNet_new_texts=sum(q["texts"] for q in ph.values()),collection_wall_seconds=sum(e["seconds"] for e in epochs),
        elapsed_scope="Collection includes serving, split setup and both groups. Per-score timings include encoding. Post-outcome A scoring is separate.")
if __name__=="__main__":
    jl(OUT/"collection_runs.jsonl",lines(WORK/"collection_runs.jsonl"));put(OUT/"cost_summary.json",compute())
