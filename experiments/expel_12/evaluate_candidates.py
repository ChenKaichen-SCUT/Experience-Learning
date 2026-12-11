"""Evaluate every registered parent. The single observed immediate label belongs to its executed dispatch."""
from collections import Counter
from itertools import combinations
import math
import numpy as np
from common12 import *
def paired(a,b):
    x=np.asarray(a,dtype=int);y=np.asarray(b,dtype=int);d=y-x;n=len(d)
    up=int((d>0).sum());down=int((d<0).sum());m=up+down
    idx=np.random.default_rng(42).integers(n,size=(10000,n));ci=np.quantile(d[idx].mean(axis=1),[.025,.975])
    return dict(games=n,G0_wins=int(x.sum()),G1_wins=int(y.sum()),G1_only=up,G0_only=down,both_won=int((x*y).sum()),both_failed=int(((1-x)*(1-y)).sum()),net=up-down,delta=float(d.mean()),paired_bootstrap_95=ci.tolist(),exact_two_sided_McNemar=min(1.,2*sum(math.comb(m,k) for k in range(min(up,down)+1))/(2**m)) if m else 1.)
def episode(row):return unz(ROOT/row["source"])
def canonical_obs(s):return s["environment"]["observation"]
def outcome(t,arm):return t[arm+"_won"]
def pair_metrics(rs):
    return paired([outcome(t,"G0") for t in rs],[outcome(t,"G1") for t in rs])
def effect_pair(by,t,aa,bb):
    p,q=by[t,aa],by[t,bb]
    return dict(left=p["arm"],right=q["arm"],same_dispatch=p["dispatch"]==q["dispatch"],improved=p["no_effect"] and not q["no_effect"],worsened=not p["no_effect"] and q["no_effect"],same_category=p["no_effect"]==q["no_effect"],same_raw_observation=p["raw_observation"]==q["raw_observation"],same_complete_receipt=p["receipt_sha256"]==q["receipt_sha256"],same_actor_feedback=p["actor_feedback"]==q["actor_feedback"],lower_forecast=q["risk"]<p["risk"],equal_forecast=q["risk"]==p["risk"])
def statsum(ts,by):
    out=dict(terminal=pair_metrics(ts),O_wins=sum(t["O_won"] for t in ts))
    out["generation"]={};out["effects"]={}
    for arm in ("O",*ARMS):
        rs=[by[t["t"],arm] for t in ts];risks=[r["risk"] for r in rs]
        out["effects"][arm]=dict(no_effect=sum(r["no_effect"] for r in rs),other_feedback=sum(not r["no_effect"] for r in rs),executed_mean_risk=float(np.mean(risks)),executed_Brier=float(np.mean([(r["risk"]-r["no_effect"])**2 for r in rs])),native_repeat_at_fork=sum(r["repeated_official"] for r in rs))
        if arm=="O":continue
        valid=[r for r in rs if r["valid_distinct"]]
        out["generation"][arm]=dict(attempts=len(rs),parseable=sum(r["candidate_dispatch"] is not None for r in rs),distinct=len(valid),fallback=len(rs)-len(valid),reasons=dict(Counter(r["parse_status"] for r in rs)),mean_distinct_candidate_risk=float(np.mean([r["risk"] for r in valid])) if valid else None)
    for l,r in (("G0","G1"),("O","G0"),("O","G1")):
        ds=[effect_pair(by,t["t"],l,r) for t in ts]
        out[l+"_vs_"+r]={k:sum(a[k] for a in ds) for k in ("same_dispatch","improved","worsened","same_category","same_raw_observation","same_complete_receipt","same_actor_feedback","lower_forecast","equal_forecast")}
        out[l+"_vs_"+r]["lower_forecast_feedback"]={k:sum(a[k] for a in ds if a["lower_forecast"]) for k in ("improved","worsened","same_category")}
    return out
def compute():
    of=get(OUT/"outcome_freeze.json");verify_files(of["files"])
    gen={r["t"]:r for r in stream(OUT/"candidate_generation_results.jsonl.gz")};risk={r["t"]:r for r in lines(OUT/"candidate_risk_predictions.jsonl")}
    ret={r["t"]:r["sources"] for r in stream(OUT/"retrieved_evidence.jsonl.gz")}
    lookup={(r["t"],r["arm"]):r for r in lines(OUT/"controlled_execution_episodes.jsonl")}
    ts=[];cs=[];by={};cases=[]
    for st in states():
        t=st["t"];n=st["decision_step"];res=gen[t];old=archive(t);prefix=old["trajectory"][:n-1]
        task=dict(t=t,group=st["group"],opening_sha256=st["opening_sha256"],step=n);ev={};refs=ret[t]
        past={s["dispatched"] for s in prefix};source_acts={q["actual_action"] for r in refs for q in r["evidence"]["observed_choices"]}
        for arm in ("O",*ARMS):
            if arm=="O":ep=old;candidate=dict(parsed=None,candidate_dispatch=None,valid_distinct=False,parse_status="original");owner="O";src=rel(oldpath(t))
            else:
                row=lookup[t,arm];ep=episode(row);candidate=res["arms"][arm];owner=row["owner"];src=row["source"]
                assert fh(ROOT/src)==row["source_sha256"] and row["parent"]==st["parent"]
            ss=ep["trajectory"];s=ss[n-1];assert [plain(x) for x in ss[:n-1]]==[plain(x) for x in prefix] and old["initial"]==ep["initial"]
            actual=s["dispatched"];score=risk[t]["scores"][arm];assert score["dispatch"]==actual
            c=dict(t=t,group=st["group"],arm=arm,step=n,owner=owner,original_dispatch=res["original_dispatch"],parsed=candidate["parsed"],candidate_dispatch=candidate["candidate_dispatch"],valid_distinct=candidate["valid_distinct"],parse_status=candidate["parse_status"],dispatch=actual,risk=score["risk"],no_effect=feedback(s),raw_observation=canonical_obs(s),actor_feedback=s["actor_feedback"],receipt_sha256=tag(s["environment"]),repeated_official=s["repeated_official_action"],matches_historical_action=actual in source_acts,previously_executed_in_current_prefix=actual in past,success=ep["success"],steps=len(ss),stop=ep["termination_reason"],source=src)
            by[t,arm]=c;cs.append(c);assert ep["success"]==ss[-1]["environment"]["won"]
            task.update({arm+"_won":int(ep["success"]),arm+"_steps":len(ss),arm+"_stop":ep["termination_reason"],arm+"_dispatch":actual,arm+"_no_effect":c["no_effect"]})
            ev[arm]=dict(dispatch=actual,risk=c["risk"],actual_raw_observation=c["raw_observation"],visible_feedback=c["actor_feedback"],native_repeat=s["repeated_official_action"],final_success=ep["success"],source=src,source_arm=owner,subsequent_real_actions=[dict(step=u["step"],action=u["dispatched"],observation=canonical_obs(u),visible=u["actor_feedback"],no_effect=feedback(u),won=u["environment"]["won"]) for u in ss[n:]])
        task.update({k:v for k,v in effect_pair(by,t,"G0","G1").items() if k not in ("left","right")})
        task["G1_avoided_G0_repeat"]=by[t,"G0"]["repeated_official"] and not by[t,"G1"]["repeated_official"]
        task["G1_avoided_O_repeat"]=by[t,"O"]["repeated_official"] and not by[t,"G1"]["repeated_official"]
        ts.append(task);cases.append(dict(t=t,group=st["group"],parent=st["parent"],states=[dict(state_id=r["state_id"],game=r["source_game_id"],similarity=r["similarity"],actions=[q["actual_action"] for q in r["evidence"]["observed_choices"]]) for r in refs],arms=ev,identical_raw=task["same_raw_observation"],identical_full_receipt=task["same_complete_receipt"],G1_avoided_G0_repeat=task["G1_avoided_G0_repeat"],G1_avoided_O_repeat=task["G1_avoided_O_repeat"]))
    assert len(ts)==15 and sum(t["O_won"] for t in ts)==0
    met=dict(primary="G1 minus G0 over all selected games",all=statsum(ts,by),by_stratum={k:statsum([t for t in ts if t["group"]==k],by) for k in GROUPS},openings={})
    for op in sorted({t["opening_sha256"] for t in ts}):
        inside=[t for t in ts if t["opening_sha256"]==op];outside=[t for t in ts if t["opening_sha256"]!=op]
        met["openings"][op]=dict(n=len(inside),group=pair_metrics(inside),without_group=pair_metrics(outside))
    p=met["all"]["terminal"]
    met["progression"]=dict(needed=get(HERE/"design.json")["gate"],net_gate=p["net"]>=3,absolute_gate=p["G1_wins"]>=3,
        stop_evidence=[t["t"] for t in ts if t["G1_won"] and not t["G0_won"] and (t["G1_avoided_G0_repeat"] or t["G1_avoided_O_repeat"])],
        discordant_G1_wins=[t["t"] for t in ts if t["G1_won"] and not t["G0_won"]])
    # Post-outcome witnesses for the qualitative gate. They never select an action.
    reviewed=[]
    for t in ts:
        if not (t["G1_won"] and not t["G0_won"]):continue
        name=t["t"];o,a,b=(by[name,arm] for arm in ("O",*ARMS))
        reviewed.append(dict(t=name,G1_new_dispatch_in_current_prefix=not b["previously_executed_in_current_prefix"],
            G0_G1_distinct_at_fork=a["dispatch"]!=b["dispatch"],different_real_observation=a["raw_observation"]!=b["raw_observation"],
            G0_no_effect_G1_other=a["no_effect"] and not b["no_effect"],G0_repeated_at_fork=a["repeated_official"],
            G1_repeated_at_fork=b["repeated_official"],O_repeated_at_fork=o["repeated_official"],
            G1_exactly_copied_a_retrieved_action=b["matches_historical_action"],environment_confirmed_win=b["success"]))
    met["progression"]["observable_witnesses"]=reviewed
    return ts,cs,met,cases
def main():
    ts,cs,m,case=compute();csvout(OUT/"task_comparison.csv",ts);csvout(OUT/"candidate_comparison.csv",cs);put(OUT/"metrics_summary.json",m);gzrows(OUT/"case_evidence.jsonl.gz",case);print(m["all"]["terminal"])
if __name__=="__main__":main()
