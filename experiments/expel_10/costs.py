"""Account physical environment operations separately from logical decisions and HTTP calls."""
from collections import Counter
from common10 import *
def http():
    return dict(requests=0,responses=0,input_tokens=0,output_tokens=0,refused_input_tokens=0,seconds=0.)
def add(counter,body,seconds=0,refused_tokens=0):
    counter["requests"]+=1;counter["seconds"]+=seconds or 0
    if body:
        u=body["usage"];counter["responses"]+=1;counter["input_tokens"]+=u["prompt_tokens"];counter["output_tokens"]+=u["completion_tokens"]
    else:counter["refused_input_tokens"]+=refused_tokens
def tally():
    evidence=[];pre=get(OUT/"controlled_state_manifest.json")["preflight_events"];new=get(OUT/"new_game_manifest.json")
    stats={};all_base=http();all_alt=http();pred_seconds=0.;total_env=0.;since=0.
    def log_phys(physical,depth,cc):
        for r in physical:
            k=r["kind"]
            if k=="reset":cc[r["purpose"]+"_resets"]+=1
            elif k=="technical_replay":cc["technical_replay_actions"]+=1
            else:
                assert k=="action";cc["prefix_replay_actions" if r["step"]<=depth else "forced_actions" if depth>=0 and r["step"]==depth+1 else "continuation_actions"]+=1
    for pol in ("pi1","pi2"):
        h=http();cc=Counter();files=sorted((OUT/"controlled_raw"/pol).glob("*.gz"))
        for f in files:
            ep=unz(f);idx=ep["forced_index"];log_phys(ep["physical"],idx,cc);pred_seconds+=ep["after_forced"]["seconds"];since+=ep["seconds"]
            total_env+=sum(s["environment_seconds"] for s in ep["trajectory"])
            entries=[]
            for c in ep["model_calls"]:
                for counter in (h,all_base):add(counter,c["response"],c["seconds"])
                entries.append([tag(c["request"]),tag(c["response"])])
            for c in ep["refused_requests"]:
                for counter in (h,all_base):add(counter,None,c["receipt"]["seconds"],c["receipt"]["input_tokens"])
                entries.append([tag(c["request"]),tag(c["receipt"])])
            evidence.append(dict(raw=rel(f),raw_sha256=fh(f),reset_sha256=tag(ep["initial"]),receipt_sha256=[tag(s["environment"]) for s in ep["trajectory"]],
                http_request_and_response_sha256=entries,after_forced_snapshot=tag(ep["after_forced"])))
        stats[pol]=dict(conditions=len(files),physical=dict(cc),base_Qwen=h)
    form=get(OUT/"formal_summary.json");formal={}
    if form["status"]=="completed":
        for arm in "ABC":
            h=http();alt=http();cc=Counter();logical_base=logical_alt=0
            for f in sorted((OUT/"formal_raw"/arm).glob("*.gz")):
                ep=unz(f);log_phys(ep["actual_physical"],-1,cc);since+=ep["seconds"]
                total_env+=sum(s["environment_seconds"] for s in ep["trajectory"]);pred_seconds+=sum(v["seconds"] for v in ep["after_states"])+sum(d["prediction_seconds"] for d in ep["decisions"])
                calls=ep["base_calls"];refusals=ep["refusals"];ds=ep["decisions"];logical_base+=len(calls)+len(refusals)
                refs=[(c["request"],c["response"],c["seconds"],0) for c in calls]+[(c["request"],None,c["receipt"]["seconds"],c["receipt"]["input_tokens"]) for c in refusals]
                flags=ep["base_cache"] if arm!="A" else [{"cache_hit":False,"request_id":tag(r[0])} for r in refs]
                assert len(flags)==len(refs)
                for (req,resp,secs,n),flag in zip(refs,flags,strict=True):
                    assert tag(req)==flag["request_id"]
                    if not flag["cache_hit"]:
                        for counter in (h,all_base):add(counter,resp,secs,n)
                for d in ds:
                    a=d["candidate"]
                    if a:
                        logical_alt+=1;c=a["receipt"]
                        if not a["cache_hit"]:
                            for counter in (alt,all_alt):add(counter,c.get("response"),c.get("seconds"),c.get("input_tokens",0))
                evidence.append(dict(raw=rel(f),raw_sha256=fh(f),reset_sha256=tag(ep["initial"]),receipt_sha256=[tag(s["environment"]) for s in ep["trajectory"]],
                    http_request_and_response_sha256=[[tag(a),tag(b)] for a,b,_,_ in refs],
                    candidate_http_sha256=[[tag(d["candidate"]["request"]),tag(d["candidate"]["receipt"])] for d in ds if d["candidate"]]))
            formal[arm]=dict(physical=dict(cc),physical_base_Qwen=h,physical_candidate_Qwen=alt,logical_base_calls=logical_base,logical_alt_calls=logical_alt)
    cache=OUT/"native_encoding_log.jsonl";enc=lines(cache) if cache.exists() else []
    nknown=len(new["discovery_events"]);discovery_note=get(OUT/"discovery_accounting.json") if (OUT/"discovery_accounting.json").exists() else {"unreceipted_reset_upper_bound":0}
    result=dict(base_Qwen=all_base,candidate_Qwen=all_alt,identity_screen=dict(receipted_resets=nknown,actions=0,Qwen_calls=0,unreceipted_reset_upper_bound=discovery_note["unreceipted_reset_upper_bound"]),
        controlled_preflight=dict(resets=sum(x["kind"]=="reset" for x in pre),prefix_replay_actions=sum(x["kind"]=="prefix_action" for x in pre),Qwen_calls=0),
        controlled=stats,formal=formal,formal_paths=form["paths"],controlled_conditions=sum(v["conditions"] for v in stats.values()),measured_episode_wall_seconds_sum=since,
        measured_trajectory_environment_seconds=total_env,MPNet_new_texts=sum(len(x["metadata"]) for x in enc),MPNet_new_encoding_seconds=sum(x["seconds"] for x in enc),
        online_diagnostics_and_formal_decision_scoring_seconds=pred_seconds,controlled_predecision_scoring_seconds=get(OUT/"controlled_prediction_cost.json")["seconds"],historical_regression_seconds=get(OUT/"regression_cost.json")["seconds"],
        arbitration_data_and_fit_seconds=get(OUT/"arbitration_model_manifest.json")["fit_seconds"],cost_scope="Reset-only screening, preflight and all physical branch operations counted separately. Timing components overlap; do not sum them as wall time.")
    if (OUT/"native_interface_audit.json").exists():
        qa=get(OUT/"native_interface_audit.json")["native_event"]
        result["separate_MPNet_cache_miss_QA"]=dict(texts=len(qa["metadata"]),seconds=qa["seconds"],physical_actions=0,Qwen=0)
    if (OUT/"timing_receipt.json").exists():result["stage_wall_seconds"]=get(OUT/"timing_receipt.json")
    return result,evidence
def publish():
    src=WORK/"native_encodings.jsonl";jl(OUT/"native_encoding_log.jsonl",lines(src) if src.exists() else [])
    result,e=tally();put(OUT/"cost_summary.json",result);gzrows(OUT/"evidence_hashes.jsonl.gz",e)
if __name__=="__main__":publish()

