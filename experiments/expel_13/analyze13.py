"""Post-seal paired outcomes, strictly shared decision histories, and observable action effects."""
import math
from collections import Counter,defaultdict
import numpy as np
from common13 import *
from continuation_policy import visible

PAIRS=(("A","B"),("A","C"),("B","C"))
TASK_HEADER=["t","game_id","split","family","opening","A_won","A_steps","A_stop","B_won","B_steps","B_stop","C_won","C_steps","C_stop"]

def mean(values):
    return sum(values)/len(values) if values else None

def aggregate_pair(tasks,left,right,interval=True):
    values=[r[right+"_won"]-r[left+"_won"] for r in tasks]
    up=values.count(1);down=values.count(-1);n=len(values);discordant=up+down
    p=min(1.,2*sum(math.comb(discordant,j) for j in range(min(up,down)+1))/2**discordant) if n else None
    ci=None
    if n and interval:
        arr=np.asarray(values,dtype=int)
        indices=np.random.default_rng(42).integers(n,size=(10000,n))
        ci=np.quantile(arr[indices].mean(axis=1),[.025,.975]).tolist()
    return dict(games=n,rescue=up,harm=down,both_won=sum(r[left+"_won"] and r[right+"_won"] for r in tasks),
                both_failed=sum(not(r[left+"_won"] or r[right+"_won"]) for r in tasks),discordant=discordant,
                net=up-down,delta=mean(values),paired_95=ci,exact_two_sided_McNemar=p)

def execution_step(ep,step,decision,prior,risk_a):
    command=step["dispatched"];n=step["step"];t=ep["t"]
    calls=[ep["base_calls"][i-1] for i in step["model_call_indices"]]
    if decision is None:
        _,canon=commands()
        original=calls[-1]["parsed_message"][2:] if calls[-1]["parsed_type"]=="action" else "N/A"
        assert canon(original)[1]==command
        a=risk_a[t,n]
        assert a["input_sha256"]==tag([prior,command])
        d=dict(original_action=original,original_dispatched_action=command,original_risk=a["risk"],alternative_risk=None,alternative=None,
               alternative_dispatched_action=None,intervention_triggered=False,replacement_accepted=False,decision_reason="static_P1",
               final_dispatched_action=command)
    else:
        d=decision
        assert d["visible_state_before"]==prior and d["final_dispatched_action"]==command
    actual=dict(dispatched=command,official=step["official_action"],raw=step["environment"]["observation"],visible=step["actor_feedback"],
                receipt_sha256=tag(step["environment"]),explicit_no_effect=feedback(step),repeated=step["repeated_official_action"])
    alt=d["alternative"]
    out={k:d.get(k) for k in ("original_action","original_dispatched_action","original_risk","alternative_dispatched_action","alternative_risk",
                               "risk_reduction","intervention_triggered","replacement_accepted","decision_reason","final_dispatched_action")}
    out.update(t=t,arm=ep["arm"],game_id=ep["game_id"],step=n,visible_state_before=prior,actual=actual,
               executed_risk=d["alternative_risk"] if d["replacement_accepted"] else d["original_risk"],
               candidate_parse_status=alt.get("reason") if alt else None,valid_distinct=bool(alt and alt.get("usable")),
               candidate_request_sha256=alt.get("request_sha256") if alt else None,
               base_request_hashes=[tag(c["request"]) for c in calls],base_response_hashes=[tag(c["response"]) for c in calls],
               original_executed_feedback=actual if d["original_dispatched_action"]==command else None,
               proposed_candidate_executed_feedback=actual if alt and alt.get("dispatch")==command else None)
    return out

def compare(left,right,ep,rows):
    a,b=ep[left],ep[right];assert a["initial"]==b["initial"] and a["first_base_prompt"]==b["first_base_prompt"]
    common=[];fork=None;paired_triggers=[]
    for x,y in zip(rows[left],rows[right]):
        for key in ("step","visible_state_before","original_action","original_dispatched_action","base_request_hashes","base_response_hashes"):
            assert x[key]==y[key],(a["t"],left,right,key)
        parent=tag([a["game_id"],tag(a["initial"]),common,x["visible_state_before"]])
        keys=("original_action","original_dispatched_action","original_risk","candidate_parse_status","valid_distinct","alternative_dispatched_action",
              "alternative_risk","replacement_accepted","decision_reason","final_dispatched_action","actual","candidate_request_sha256")
        pair=dict(t=a["t"],step=x["step"],parent=parent,base_request_hashes=x["base_request_hashes"],base_response_hashes=x["base_response_hashes"],
                  left={k:x[k] for k in keys},right={k:y[k] for k in keys})
        if (left,right)==("B","C"):
            assert x["intervention_triggered"]==y["intervention_triggered"] and x["original_risk"]==y["original_risk"]
            if x["intervention_triggered"]:paired_triggers.append(pair)
        if x["final_dispatched_action"]!=y["final_dispatched_action"]:
            fork=pair
            break
        assert x["actual"]==y["actual"]
        common.append([x["final_dispatched_action"],x["actual"]["receipt_sha256"],x["actual"]["visible"]])
    if not fork:assert len(rows[left])==len(rows[right]) and a["success"]==b["success"] and a["termination_reason"]==b["termination_reason"]
    return dict(t=a["t"],left=left,right=right,reset_sha256=tag(a["initial"]),prefix=common,first_fork=fork,left_won=a["success"],right_won=b["success"]),paired_triggers

def calibration(rows):
    def stats(subset):
        scored=[r for r in subset if r["executed_risk"] is not None]
        per=defaultdict(list)
        for r in subset:per[r["t"]].append(r["actual"]["explicit_no_effect"])
        return dict(actions=len(subset),no_effect=sum(r["actual"]["explicit_no_effect"] for r in subset),
                    no_effect_rate=mean([r["actual"]["explicit_no_effect"] for r in subset]),game_equal_no_effect_rate=mean([mean(v) for v in per.values()]),
                    contributing_games=len(per),scored=len(scored),Brier=mean([(r["executed_risk"]-r["actual"]["explicit_no_effect"])**2 for r in scored]))
    result={}
    for arm in ARMS:
        subset=[r for r in rows if r["arm"]==arm]
        result[arm]={"all":stats(subset),"high":stats([r for r in subset if r["executed_risk"] is not None and r["executed_risk"]>=.50]),
                     "low":stats([r for r in subset if r["executed_risk"] is not None and r["executed_risk"]<.50])}
    return result

def funnel(rows):
    steps=len(rows)
    triggers=[r for r in rows if r["intervention_triggered"]]
    valid=[r for r in triggers if r["valid_distinct"]]
    low=[r for r in valid if r["alternative_risk"] is not None and r["alternative_risk"]<.50]
    gap=[r for r in low if r["risk_reduction"]>=.20]
    changed=[r for r in rows if r["replacement_accepted"]]
    assert gap==changed
    counts=[("high_risk",len(triggers)),("valid_distinct",len(valid)),("alternative_below_half",len(low)),("also_meets_reduction",len(gap)),("actually_replaced",len(changed))]
    sequence={}
    previous=steps
    for key,n in counts:
        sequence[key]=dict(count=n,fraction_of_previous=n/previous if previous else None,fraction_of_decisions=n/steps if steps else None)
        previous=n
    return dict(decisions=steps,funnel=sequence,generated=sum(r["candidate_request_sha256"] is not None for r in rows),games_with_replacement=len({r["t"] for r in changed}),
                replaced_no_effect=sum(r["actual"]["explicit_no_effect"] for r in changed),replaced_no_effect_rate=mean([r["actual"]["explicit_no_effect"] for r in changed]),
                generation_status=dict(Counter(r["candidate_parse_status"] for r in triggers)),decision_reasons=dict(Counter(r["decision_reason"] for r in rows)))

def build():
    check_stage("outcome_freeze");check_stage("diagnostic_freeze")
    risk_a={(r["t"],r["step"]):r for r in stream(OUT/"A_posthoc_risks.jsonl.gz")}
    tasks=[];episodes=[];rows=[];forks=[];matches=[];evidence=[]
    for g in games():
        t=g["task_id"];task=dict(t=t,game_id=g["game_id"],split=g["split"],family=g["task_type"],opening=g["opening_sha256"])
        ep={};decisions={}
        for arm in ARMS:
            p=episode_path(t,arm);e=ep[arm]=unz(p);ss=e["trajectory"]
            assert e["success"]==bool((ss[-1]["environment"] if ss else e["initial"])["won"])
            task.update({arm+"_won":int(e["success"]),arm+"_steps":len(ss),arm+"_stop":e["termination_reason"]})
            episodes.append(dict(t=t,arm=arm,source=rel(p),sha256=fh(p),won=e["success"],stop=e["termination_reason"],steps=len(ss)))
            prefix=[];current=[]
            for i,s in enumerate(ss):
                before=visible(e["initial"],prefix)
                d=None if arm=="A" else e["decisions"][i]
                r=execution_step(e,s,d,before,risk_a);rows.append(r);current.append(r);prefix.append(s)
                if arm=="C" and d["intervention_triggered"]:
                    alt=d["alternative"] or {}
                    evidence.append(dict(t=t,step=i+1,visible_state=before,original=d["original_action"],p_original=d["original_risk"],
                                         sources=alt.get("sources",[]),candidate=alt.get("dispatch"),p_candidate=d["alternative_risk"],
                                         selection=d["decision_reason"],actual=r["actual"],request_sha256=alt.get("request_sha256")))
            decisions[arm]=current
        for a,b in PAIRS:
            fork,strict=compare(a,b,ep,decisions);forks.append(fork);matches.extend(strict)
        tasks.append(task)
    sums={arm:dict(games=len(tasks),wins=sum(r[arm+"_won"] for r in tasks),rate=mean([r[arm+"_won"] for r in tasks]),
                   stops=dict(Counter(r[arm+"_stop"] for r in tasks)),successful_path_steps=[r[arm+"_steps"] for r in tasks if r[arm+"_won"]]) for arm in ARMS}
    pairs={r+"-"+l:aggregate_pair(tasks,l,r) for l,r in PAIRS}
    subsets={}
    for category,keys in (("family",get(OUT/"new_game_manifest.json")["quota"]),("split",["valid_train","train"]),("opening",sorted({t["opening"] for t in tasks}))):
        table={}
        for key in keys:
            inside=[t for t in tasks if t[category]==key]
            entry=dict(games=len(inside),wins={a:sum(t[a+"_won"] for t in inside) for a in ARMS},
                       net={b+"-"+a:aggregate_pair(inside,a,b,False)["net"] for a,b in PAIRS})
            if category=="opening":
                outside=[t for t in tasks if t[category]!=key]
                entry["leave_out"]={b+"-"+a:aggregate_pair(outside,a,b,False) for a,b in PAIRS}
            table[key]=entry
        subsets[category]=table
    openings=subsets["opening"]
    cluster=None
    if len(openings)>1:
        indices=np.random.default_rng(42).integers(len(openings),size=(10000,len(openings)))
        size=np.array([r["games"] for r in openings.values()])[indices].sum(axis=1)
        cluster={k:np.quantile(np.array([r["net"][k] for r in openings.values()])[indices].sum(axis=1)/size,[.025,.975]).tolist() for k in pairs}
    patterns={s:[] for s in ("000","001","010","011","100","101","110","111")}
    for row in tasks:patterns["".join(str(row[a+"_won"]) for a in ARMS)].append(row["t"])
    metric=dict(arms=sums,patterns_ABC=patterns,pairs=pairs,subsets=subsets,cluster_bootstrap_95=cluster,bootstrap_seed=42,bootstrap_draws=10000,
                numerical_gate_met=(pairs["C-A"]["net"]>=4 and pairs["C-B"]["net"]>=3 and len(patterns["001"])>=2) if tasks else None,
                evaluable=bool(tasks),fixed_criteria=get(HERE/"design.json")["gate"])
    candidate={arm:funnel([r for r in rows if r["arm"]==arm]) for arm in ("B","C")}
    candidate["shared_BC"]=dict(triggers=len(matches),valid={a:sum(r[k]["valid_distinct"] for r in matches) for a,k in (("B","left"),("C","right"))},
        accepted={a:sum(r[k]["replacement_accepted"] for r in matches) for a,k in (("B","left"),("C","right"))},
        different_candidates_both_retained=sum(r["left"]["alternative_dispatched_action"]!=r["right"]["alternative_dispatched_action"] and
        not r["left"]["replacement_accepted"] and not r["right"]["replacement_accepted"] for r in matches))
    return tasks,episodes,rows,forks,matches,evidence,candidate,calibration(rows),metric

def write():
    ts,eps,rs,fs,strict,evidence,candidates,risks,m=build()
    if ts:csvout(OUT/"task_comparison.csv",ts)
    else:raw(OUT/"task_comparison.csv",(",".join(TASK_HEADER)+"\n").encode())
    jl(OUT/"execution_episodes.jsonl",eps)
    for n,data in [("decision_trace",rs),("first_divergence_evidence",fs),("matched_BC_candidates",strict),("retrieved_evidence",evidence)]:
        gzrows(OUT/(n+".jsonl.gz"),data)
    for n,data in [("candidate_statistics",candidates),("risk_calibration",risks),("metrics_summary",m)]:
        put(OUT/(n+".json"),data)
    print("Paired results",m["pairs"],flush=True)
if __name__=="__main__":write()
