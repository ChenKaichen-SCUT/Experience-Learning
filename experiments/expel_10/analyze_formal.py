"""Count paired real outcomes. A closed gate leaves task labels and estimates undefined."""
from collections import defaultdict,Counter
import numpy as np
from common10 import *
from engineering.temporal import feedback_label
def paired(x,y):
    v=np.asarray(x,dtype=int)-np.asarray(y,dtype=int);rng=np.random.default_rng(42)
    ci=np.quantile(v[rng.integers(len(v),size=(10000,len(v)))].mean(1),[.025,.975])
    return dict(rescues=int((v>0).sum()),harms=int((v<0).sum()),net=int(v.sum()),difference=float(v.mean()),paired_95pct=ci.tolist(),bootstrap_draws=10000,unit="game")
def analyze():
    fr=get(OUT/"formal_evaluation_freeze.json");games=get(OUT/"new_game_manifest.json")["games"]
    if not fr["eligible"]:
        assert not list((OUT/"formal_raw").glob("*/*.gz"))
        jl(OUT/"agent_execution_episodes.jsonl",[]);gzrows(OUT/"decision_trace.jsonl.gz",[])
        raw(OUT/"task_comparison.csv",b"t,game_id,split,A,B,C\n")
        result=dict(status="not_run",reason="controlled_gate_not_met" if not fr["gate"]["eligible_to_run_formal"] else "insufficient_novel_games",
            paths=0,registered_games=len(games),paired_results=None,success_rates=None,formal_use_metrics=None,cases=None)
        put(OUT/"formal_summary.json",result);return result
    tasks=[];episodes=[];traces=[];stats={};cases=defaultdict(list)
    for g in games:
        t=g["task_id"];row=dict(t=t,game_id=g["game_id"],split=g["split"]);arms={}
        for k in fr["arms"]:
            path=OUT/"formal_raw"/k/(t+".json.gz");z=unz(path);assert tag(fr)==z["freeze"];arms[k]=z;row[k]=int(z["success"])
            episodes.append(dict(t=t,game_id=g["game_id"],split=g["split"],arm=k,success=z["success"],actions=len(z["trajectory"]),termination_reason=z["termination_reason"],raw_file=rel(path),raw_sha256=fh(path)))
            for d,s,post in zip(z["decisions"],z["trajectory"],z["after_states"],strict=True):
                assert d["dispatched"]==s["dispatched"]
                c=d["candidate"];e=d["decision"];r=dict(t=t,game_id=g["game_id"],arm=k,step=s["step"],before=d["before"],original=d["original"],original_dispatched=d["original_dispatched"],candidate=c["dispatch"] if c else None,
                    candidate_request=tag(c["request"]) if c else None,candidate_reason=c["reason"] if c else None,decision=e,reason=d["reason"],scores=d["scores"],choice=d["choice"],actual_action=s["dispatched"],actual_feedback=s["actor_feedback"],
                    receipt_sha256=tag(s["environment"]),no_effect=feedback_label(dict(raw_environment_observation=s["environment"]["observation"])),D_hat=post["D_hat"],actual_remaining_if_success=len(z["trajectory"])-s["step"] if z["success"] else None)
                traces.append(r)
                if k=="C" and e and e.get("reason")=="arbiter":cases["disagreement_choose_"+("P" if e["J"]==e["P"] else "E")].append(r)
                if k=="C" and c and not c["usable"]:cases["alternative_unusable"].append(r)
        for i,(a,b) in enumerate(zip(arms["B"]["decisions"],arms["C"]["decisions"])):
            assert a["before"]==b["before"] and a["base_call_ids"]==b["base_call_ids"]
            assert a["candidate"]["request"]==b["candidate"]["request"] and a["candidate"]["receipt"]==b["candidate"]["receipt"]
            if a["dispatched"]!=b["dispatched"]:break
        if not row["A"] and not row["B"] and row["C"]:cases["only_C_solves"].append(row)
        if row["B"] and not row["C"]:cases["B_wins_C_fails"].append(row)
        tasks.append(row)
    limits={}
    for k in "ABC":
        ts=[q for q in traces if q["arm"]==k];eps=[r for r in episodes if r["arm"]==k];Brier=[];D=[];choices=Counter()
        for q in ts:
            scores=q["scores"];selected=next((s for s in scores if s["dispatched_command"]==q["actual_action"]),None)
            if selected:Brier.append((selected["p_no_effect"]-q["no_effect"])**2)
            if q["actual_remaining_if_success"] is not None:D.append(abs(q["D_hat"]-q["actual_remaining_if_success"]))
            d=q["decision"]
            if d and d.get("reason")=="arbiter":
                choices["disagreement"]+=1;choices["arbiter_"+("P" if d["J"]==d["P"] else "E")]+=int(k=="C")
            if d and d.get("reason")=="agreement":choices["agreement"]+=1
            if d and d.get("reason")=="tie_keep_original":choices["score_ties"]+=1
        stats[k]=dict(successes=sum(q[k] for q in tasks),rate=sum(q[k] for q in tasks)/len(tasks),decisions=len(ts),valid_distinct=sum(q["candidate_reason"]=="valid_distinct" for q in ts),changed=sum(q["actual_action"]!=q["original_dispatched"] for q in ts),
            parse_failures=sum(q["candidate_reason"]=="candidate_parse_failure" for q in ts),technical_fallback=sum(q["reason"] in ("candidate_technical_error","predictor_technical_error") for q in ts),equal_candidates=sum(q["candidate_reason"]=="same_dispatched_command" for q in ts),choices=dict(choices),
            actual_no_effect=sum(q["no_effect"] for q in ts),risk_brier=float(np.mean(Brier)) if Brier else None,n_risk=len(Brier),D_MAE_successful_paths=float(np.mean(D)) if D else None,successful_task_steps=[r["actions"] for r in eps if r["success"]])
    comp={k+"-"+h:paired([r[k] for r in tasks],[r[h] for r in tasks]) for k,h in ("BA","CA","CB")}
    for key in ("only_C_solves","B_wins_C_fails","disagreement_choose_E","disagreement_choose_P","alternative_unusable"):
        limits[key]=min(cases[key],key=lambda r:tag([42,key,r["game_id"],r.get("step")])) if cases[key] else None
    only=sum(not r["A"] and not r["B"] and r["C"] for r in tasks);result=dict(status="completed",paths=len(episodes),games=len(tasks),arm_metrics=stats,paired_results=comp,only_C_successes=only,cases=limits,
        meets_preregistered_large_study_thresholds=comp["C-A"]["net"]>=4 and comp["C-B"]["net"]>=3 and only>=2)
    jl(OUT/"agent_execution_episodes.jsonl",episodes);gzrows(OUT/"decision_trace.jsonl.gz",traces);csvout(OUT/"task_comparison.csv",tasks);put(OUT/"formal_summary.json",result);return result
if __name__=="__main__":print(analyze()["status"])

