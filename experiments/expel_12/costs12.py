from common12 import *
from collections import Counter
def summary(records):
    return dict(calls=len(records),input_tokens=sum((r.get("response") or {}).get("usage",{}).get("prompt_tokens",0) for r in records),output_tokens=sum((r.get("response") or {}).get("usage",{}).get("completion_tokens",0) for r in records),seconds=sum(r.get("seconds",0.) for r in records))
def compute():
    gr=lines(OUT/"candidate_generation_results.jsonl.gz");gs={a:summary([q["arms"][a]["receipt"] for q in gr]) for a in ARMS}
    es=lines(OUT/"controlled_execution_episodes.jsonl");unique=[r for r in es if r["physical_new_condition"]];bs=[];replayed=[];events=[];refusals=[];pathsec=0.;counts=Counter()
    for q in unique:
        ep=unz(ROOT/q["source"]);n=ep["replayed_base_calls"];replayed+=ep["base_calls"][:n];bs+=ep["base_calls"][n:];refusals+=ep["refused_requests"];events+=ep["physical"];pathsec+=ep["seconds"]
        counts["physical_prefix_actions"]+=ep["decision_step"]-1;counts["physical_fork_and_subsequent_actions"]+=len(ep["trajectory"])-ep["decision_step"]+1
    ev=lines(OUT/"encoding_events.jsonl");newv=lines(OUT/"additional_embeddings.jsonl.gz")
    return dict(generation=gs,new_base=summary(bs),new_base_refusals=len(refusals),replayed_archived_base_calls=len(replayed),
        physical_Qwen_calls=sum(a["calls"] for a in gs.values())+len(bs)+len(refusals),total_input_tokens=sum(a["input_tokens"] for a in gs.values())+summary(bs)["input_tokens"],total_output_tokens=sum(a["output_tokens"] for a in gs.values())+summary(bs)["output_tokens"],
        logical_branches=len(es),physically_new_branches=len(unique),reused_original=sum(q["owner"]=="O" for q in es),shared_new_branch=sum(not q["physical_new_condition"] and q["owner"]!="O" for q in es),
        physical_resets=sum(r["kind"]=="reset" for r in events),physical_actions=sum(r["kind"]=="action" for r in events),technical_restores=sum(r.get("purpose")=="technical_restore" for r in events),technical_replay_actions=sum(r["kind"]=="technical_replay" for r in events),**dict(counts),
        MPNet_new_texts=len(newv),MPNet_new_chunks=sum(len(v["metadata"]["chunk_sizes"]) for v in newv),MPNet_online_seconds=sum(v["seconds"] for v in ev),diagnostic_risk_scores=3*len(gr),generation_and_forecast_wall_seconds=get(OUT/"generation_time.json")["seconds"],controlled_collection_wall_seconds=get(OUT/"collection_time.json")["seconds"],sum_new_path_wall_seconds=pathsec,risk_training_runs=0,progress_training_runs=0)
if __name__=="__main__":put(OUT/"cost_summary.json",compute())
