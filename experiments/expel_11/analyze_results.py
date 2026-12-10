"""Paired real outcomes, executed-action calibration and strictly matched first divergences."""
from collections import Counter,defaultdict
import math
import numpy as np
from common11 import *
from continuation_policy import visible
from engineering.temporal import feedback_label
def mean(a):return sum(a)/len(a) if a else None
def yn(s):return feedback_label({"raw_environment_observation":s["environment"]["observation"]})
def physical(s):
    return dict(command=s["dispatched"],official=s["official_action"],visible=s["actor_feedback"],raw=s["environment"]["observation"],receipt_sha256=tag(s["environment"]),no_effect=yn(s),won=s["environment"]["won"],done=s["environment"]["done"])
def proposal(ep,s):
    cs=[ep["base_calls"][i-1] for i in s["model_call_indices"]];assert cs
    return cs[-1]["parsed_message"][2:] if cs[-1]["parsed_type"]=="action" else "N/A"
def path_base(ep,s):return [(ep["base_calls"][i-1]["request"],ep["base_calls"][i-1]["response"]) for i in s["model_call_indices"]]
def pairs(xs,ys):
    v=np.asarray(ys,dtype=int)-np.asarray(xs,dtype=int);up=int((v>0).sum());down=int((v<0).sum());n=up+down
    ci=np.quantile(v[np.random.default_rng(42).integers(len(v),size=(10000,len(v)))].mean(axis=1),[.025,.975]).tolist()
    pv=min(1.,2*sum(math.comb(n,k) for k in range(min(up,down)+1))/(2**n)) if n else 1.
    return dict(A_success=sum(xs),B_success=sum(ys),A_rate=mean(xs),B_rate=mean(ys),rescue=up,harm=down,both_success=sum(a and b for a,b in zip(xs,ys)),both_fail=sum(not(a or b) for a,b in zip(xs,ys)),net=up-down,delta=float(v.mean()),paired_95_interval=ci,exact_two_sided_McNemar=pv,bootstrap_draws=10000,seed=42)
def calibration(rows):
    out={}
    def part(rs):
        vals=[r for r in rs if r["executed_risk"] is not None]
        return dict(actions=len(rs),scored=len(vals),actual_no_effect=sum(r["actual_no_effect_label"] for r in rs),frequency=mean([r["actual_no_effect_label"] for r in rs]),
            mean_risk=mean([r["executed_risk"] for r in vals]),Brier=mean([(r["executed_risk"]-r["actual_no_effect_label"])**2 for r in vals]))
    for arm in "AB":
        aa=[r for r in rows if r["arm"]==arm];out[arm]={}
        for name,rs in [("all",aa),("high",[r for r in aa if r["executed_risk"] is not None and r["executed_risk"]>=.5]),("low",[r for r in aa if r["executed_risk"] is not None and r["executed_risk"]<.5])]:
            per={t:part([r for r in rs if r["t"]==t]) for t in sorted({r["t"] for r in rs})};vs=list(per.values())
            out[arm][name]=dict(pooled=part(rs),equal_game=dict(contributing_games=len(vs),mean_actions=mean([v["actions"] for v in vs]),mean_no_effect_count=mean([v["actual_no_effect"] for v in vs]),**{k:mean([v[k] for v in vs if v[k] is not None]) for k in ("frequency","mean_risk","Brier")}),by_game=per)
    return out
def compare(t,ep,rr):
    a,b=ep["A"],ep["B"];assert a["initial"]==b["initial"] and a["first_base_prompt"]==b["first_base_prompt"]
    pref=[];base_hashes=[];base_responses=[]
    for i,(x,y) in enumerate(zip(a["trajectory"],b["trajectory"])):
        row=rr["B"][i];ba=path_base(a,x);bb=path_base(b,y)
        assert ba==bb and proposal(a,x)==row["original_action"]==proposal(b,y) and x["dispatched"]==row["original_dispatched_action"]
        assert rr["A"][i]["visible_state_before"]==row["visible_state_before"]
        base_hashes.extend(tag(req) for req,_ in ba);base_responses.extend(tag(rep) for _,rep in ba)
        if x["dispatched"]!=y["dispatched"]:
            assert row["replacement_accepted"] and y["dispatched"]==row["alternative_dispatched_action"]
            return dict(t=t,game_id=a["game_id"],diverged=True,step=i+1,matched_prefix=pref,reset_sha256=tag(a["initial"]),base_request_sha256=base_hashes,base_response_sha256=base_responses,
                visible_state_before=row["visible_state_before"],original_proposal=row["original_action"],original_risk=row["original_risk"],alternative_risk=row["alternative_risk"],risk_reduction=row["risk_reduction"],
                A_actual=physical(x),B_actual=physical(y),A_success=a["success"],B_success=b["success"])
        assert x["environment"]==y["environment"] and x["actor_feedback"]==y["actor_feedback"] and x["official_action"]==y["official_action"]
        pref.append(dict(step=i+1,dispatch=x["dispatched"],feedback=x["actor_feedback"],receipt_sha256=tag(x["environment"])))
    assert len(a["trajectory"])==len(b["trajectory"]) and a["success"]==b["success"] and a["termination_reason"]==b["termination_reason"]
    return dict(t=t,game_id=a["game_id"],diverged=False,step=None,matched_prefix=pref,reset_sha256=tag(a["initial"]),base_request_sha256=base_hashes,base_response_sha256=base_responses,A_success=a["success"],B_success=b["success"])
def build():
    seal=get(OUT/"outcome_freeze.json");assert all(fh(ROOT/k)==v for k,v in seal["files"].items())
    games=get(OUT/"new_game_manifest.json")["games"];post={(r["t"],r["step"]):r for r in stream(OUT/"A_posthoc_risks.jsonl.gz")}
    tasks=[];forks=[];rows=[];eps=[];stops=defaultdict(Counter)
    for g in games:
        t=g["task_id"];ep={};rr={};task=dict(t=t,game_id=g["game_id"],split=g["split"],opening_sha256=g["opening_sha256"])
        for k in "AB":
            f=OUT/"episodes"/k/(t+".json.gz");z=unz(f);ep[k]=z;rs=[];ss=[]
            task[k+"_won"]=int(z["success"]);task[k+"_steps"]=len(z["trajectory"]);task[k+"_stop"]=z["termination_reason"];stops[k][z["termination_reason"]]+=1
            for i,s in enumerate(z["trajectory"]):
                state=visible(z["initial"],ss);ss.append(s);y=yn(s);effect=physical(s)
                if k=="A":
                    q=post[t,i+1];assert q["input_sha256"]==tag([state,s["dispatched"]])
                    r=dict(visible_state_before=state,decision_step=i+1,original_action=proposal(z,s),original_dispatched_action=s["dispatched"],original_risk=q["risk"],original_score_error=q["error"],
                        intervention_triggered=False,alternative=None,alternative_dispatched_action=None,alternative_risk=None,risk_reduction=None,replacement_accepted=False,decision_reason="native_no_intervention",
                        final_dispatched_action=s["dispatched"],risk_model_sha256=RISK_SHA,feature_version=q["feature_version"],original_input_sha256=q["input_sha256"],risk_scoring_seconds=q["seconds"],scored_when="after_outcome_freeze")
                else:
                    r=dict(z["decisions"][i],scored_when="before_dispatch");assert state==r["visible_state_before"] and s["dispatched"]==r["final_dispatched_action"]
                changed=r["replacement_accepted"];alt=r["alternative"];r.update(arm=k,t=t,game_id=g["game_id"],actual_environment_feedback=effect,actual_no_effect_label=y,
                    alternative_action=alt.get("parsed") if alt else None,executed_risk=r["alternative_risk"] if changed else r["original_risk"],
                    original_observed_feedback=None if changed else effect,alternative_observed_feedback=effect if changed else None)
                rs.append(r)
            rr[k]=rs;rows+=rs
            eps.append(dict(t=t,game_id=g["game_id"],arm=k,split=g["split"],opening_sha256=g["opening_sha256"],reset_sha256=tag(z["initial"]),success=z["success"],termination_reason=z["termination_reason"],actions=len(ss),
                raw_file=rel(f),raw_sha256=fh(f),receipts=[tag(u["environment"]) for u in ss],base_http_sha256=[[tag(c["request"]),tag(c["response"])] for c in z["base_calls"]],
                candidate_http_sha256=[[a["request_sha256"],a.get("response_sha256")] for r in z["decisions"] if (a:=r["alternative"]) and a.get("request_sha256")]))
        fk=compare(t,ep,rr);forks.append(fk);task.update(first_fork_step=fk["step"],B_triggers=sum(r["intervention_triggered"] for r in rr["B"]),B_replacements=sum(r["replacement_accepted"] for r in rr["B"]),A_no_effect=sum(r["actual_no_effect_label"] for r in rr["A"]),B_no_effect=sum(r["actual_no_effect_label"] for r in rr["B"]))
        tasks.append(task)
    eligible=[r for r in rows if r["arm"]=="B"];trig=[r for r in eligible if r["intervention_triggered"]];accepted=[r for r in trig if r["replacement_accepted"]]
    act=dict(decisions=len(eligible),triggered=len(trig),effective_distinct_alternatives=sum(bool(r["alternative"] and r["alternative"]["usable"]) for r in trig),
        met_replacement_criteria=len(accepted),actual_changed=sum(r["original_dispatched_action"]!=r["final_dispatched_action"] for r in eligible),actual_no_effect_after_replacement=sum(r["actual_no_effect_label"] for r in accepted),
        not_triggered_fraction=1-len(trig)/len(eligible),retained_original_fraction=1-len(accepted)/len(eligible),reasons=dict(Counter(r["decision_reason"] for r in eligible)),
        games_no_trigger=sum(r["B_triggers"]==0 for r in tasks),games_trigger_no_change=sum(r["B_triggers"]>0 and r["B_replacements"]==0 for r in tasks),games_changed=sum(r["B_replacements"]>0 for r in tasks))
    main=pairs([r["A_won"] for r in tasks],[r["B_won"] for r in tasks]);rooms={}
    for h in sorted({r["opening_sha256"] for r in tasks}):
        gg=[r for r in tasks if r["opening_sha256"]==h];x=[r["B_won"]-r["A_won"] for r in gg];net=sum(x)
        rooms[h]=dict(games=len(gg),tasks=[r["t"] for r in gg],A_success=sum(r["A_won"] for r in gg),B_success=sum(r["B_won"] for r in gg),rescues=x.count(1),harms=x.count(-1),net=net,leave_out_net=main["net"]-net,leave_out_delta=(main["net"]-net)/(len(tasks)-len(gg)))
    fr=[r for r in forks if r["diverged"]];effects=Counter(("no_effect" if r["A_actual"]["no_effect"] else "effect")+"_to_"+("no_effect" if r["B_actual"]["no_effect"] else "effect") for r in fr)
    split_table={}
    for split in sorted({r["split"] for r in tasks}):
        gg=[r for r in tasks if r["split"]==split];split_table[split]=dict(games=len(gg),A_success=sum(r["A_won"] for r in gg),B_success=sum(r["B_won"] for r in gg),net=sum(r["B_won"]-r["A_won"] for r in gg))
    summary=dict(paired=main,meets_net_four=main["net"]>=4,rooms=rooms,by_source=split_table,historical_task_family_counts=dict(Counter(g["task_type"] for g in games)),termination={k:dict(v) for k,v in stops.items()},forks=dict(count=len(fr),never_diverged=len(tasks)-len(fr),immediate_feedback=dict(effects),A_no_effect=sum(r["A_actual"]["no_effect"] for r in fr),B_no_effect=sum(r["B_actual"]["no_effect"] for r in fr)),
        original_successful_games=dict(no_action_change=sum(r["A_won"] and r["B_replacements"]==0 for r in tasks),changed_but_still_successful=sum(r["A_won"] and r["B_won"] and r["B_replacements"]>0 for r in tasks),changed_and_now_failed=main["harm"]),
        source_counts=dict(Counter(g["split"] for g in games)),independent_openings=len(rooms))
    return tasks,eps,rows,forks,act,calibration(rows),summary
def publish():
    tasks,eps,rows,forks,act,cal,summary=build()
    csvout(OUT/"task_comparison.csv",tasks);jl(OUT/"execution_episodes.jsonl",eps);gzrows(OUT/"decision_trace.jsonl.gz",rows);jl(OUT/"first_divergence_evidence.jsonl",forks)
    for n,x in (("intervention_statistics",act),("risk_calibration",cal),("metrics_summary",summary)):put(OUT/(n+".json"),x)
    print(summary["paired"],flush=True)
if __name__=="__main__":publish()
