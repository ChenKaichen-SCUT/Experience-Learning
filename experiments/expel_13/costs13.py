"""Per-arm logical and physical model work, reset-only screening and formal environment events."""
from collections import Counter, defaultdict
from common13 import *
from runpy import run_path
_http_counters=run_path(str(E[11].parent/"costs.py"))
empty, count=_http_counters["empty"],_http_counters["count"]

def compute():
    unique={};total_base=empty();logical=empty();candidates=empty();environment=Counter();by_arm={}
    post=lines(OUT/"A_posthoc_risks.jsonl.gz")
    for arm in ARMS:
        base=empty();new_base=empty();cand=empty();env=Counter();risk_seconds=0.;recall_seconds=0.;recalls=0;reuses=0;scores=0;elapsed=0.
        for g in games():
            ep=unz(episode_path(g["task_id"],arm))
            elapsed+=ep["wall_seconds"]
            for v in ep["physical"]:
                key="reset_"+v["purpose"] if v["kind"]=="reset" else v["kind"]
                env[key]+=1;environment[key]+=1
            calls=[(c["request"],c["response"],c["seconds"],0) for c in ep["base_calls"]]
            calls.extend((q["request"],None,q["receipt"]["seconds"],q["receipt"].get("input_tokens",0)) for q in ep["refused_requests"])
            for tr,(req,rep,seconds,denied) in zip(ep["transport"],calls,strict=True):
                assert tag(req)==tr["request_sha256"]
                key=tr["receipt_key"];value=(tag(req),tag(rep),tr["first_caller"])
                assert key==tag([g["task_id"],get(OUT/"formal_evaluation_freeze.json")["runtime_hash"],tag(req),tr["index"]])
                count(base,rep,seconds,denied);count(logical,rep,seconds,denied)
                if key in unique:
                    assert unique[key]==value;reuses+=1
                else:
                    assert tr["first_caller"]["arm"]==arm
                    unique[key]=value;count(new_base,rep,seconds,denied);count(total_base,rep,seconds,denied)
            for d in ep["decisions"]:
                risk_seconds+=d["risk_scoring_seconds"];scores+=1
                alt=d["alternative"]
                if not alt:continue
                scores+=int(bool(alt.get("usable")))
                if arm=="C":
                    recalls+=1;recall_seconds+=alt.get("retrieval_seconds",0.)
                if alt.get("request"):
                    r=alt["receipt"]
                    for target in (cand,candidates):count(target,r.get("response"),r.get("seconds",0),r.get("input_tokens",0))
        if arm=="A":scores=len(post);risk_seconds=sum(v["seconds"] for v in post)
        by_arm[arm]=dict(logical_base=base,physical_base=new_base,exact_request_reuses=reuses,candidate=cand,environment=dict(env),
                         recall_calls=recalls,recall_seconds=recall_seconds,risk_scores=scores,risk_seconds_including_encoding=risk_seconds,sum_episode_seconds=elapsed)
    ids=get(OUT/"identity_audit.json")
    vectors=lines(OUT/"encoding_events.jsonl")
    screen_seconds=get(OUT/"screen_time.json")["seconds"]
    online_seconds=sum(e["seconds"] for e in lines(OUT/"collection_runs.jsonl"))
    post_seconds=get(OUT/"diagnostic_time.json")["seconds"]
    return dict(by_arm=by_arm,logical_base=logical,physical_base=total_base,physical_candidates=candidates,
        physical_Qwen_requests=total_base["requests"]+candidates["requests"],physical_input_tokens=total_base["input_tokens"]+candidates["input_tokens"],
        physical_output_tokens=total_base["output_tokens"]+candidates["output_tokens"],retrievals=by_arm["C"]["recall_calls"],
        native_new_MPNet_texts=sum(len(e["keys"]) for e in vectors),MPNet_seconds=sum(e["seconds"] for e in vectors),risk_scoring_seconds=sum(v["risk_seconds_including_encoding"] for v in by_arm.values()),
        screening_resets=ids["reset_counts"].get("E13_screen_only",0),reused_screen_receipts=ids["reset_counts"].get("E10_screen_only",0),
        formal_resets=environment["reset_start"],actual_actions=environment["action"],restore_resets=environment["reset_technical_restore"],
        technical_replay_actions=environment["technical_replay"],formal_paths=3*len(games()),screen_seconds=screen_seconds,
        formal_collection_seconds=online_seconds,post_A_seconds=post_seconds,
        total_measured_execution_seconds=screen_seconds+online_seconds+post_seconds,
        total_time_scope="Non-overlapping wall time of identity screening, formal collection and post-outcome A scoring. Offline verification and software development are outside this measurement.",
        risk_training=0,progress_training=0,value_training=0,new_experience_distillation=0,old_controlled_environment_paths=0)
if __name__=="__main__":put(OUT/"cost_summary.json",compute())
