"""Evaluate the preregistered 16 independent games, separately under each continuation policy."""
from collections import Counter,defaultdict
from common10 import *
def sign(x):return (x>0)-(x<0)
def event(r):
    return dict(actual_dispatched_action=r["dispatched"],raw_environment_observation=r["environment"]["observation"],visible_observation=r["actor_feedback"],receipt_sha256=tag(r["environment"]))
def risk_metrics(rs):
    return dict(n=len(rs),actual_no_effect=sum(y for p,y in rs),mean_risk=sum(p for p,y in rs)/len(rs),brier=sum((p-y)**2 for p,y in rs)/len(rs),threshold_correct=sum((p>=.5)==bool(y) for p,y in rs))
def summarize(rs):
    cnt=Counter();dif=[];err=[];ranks=Counter();hist=Counter();risk=defaultdict(list);res=defaultdict(list)
    for q in rs:
        e,p,j=[bool(q[k+"_won"]) for k in ("E","P","J")]
        for k in ("E","P","J"):
            cnt[k+"_won"]+=q[k+"_won"];cnt[k+"_wins_on_static_fail"]+=q[k+"_won"] and not q["static_win"]
        cnt["any_win_on_static_fail"]+=(e or p) and not q["static_win"]
        cnt["P_rescues"]+=p and not e;cnt["P_harms"]+=e and not p
        cnt["J_rescues"]+=j and not e;cnt["J_harms"]+=e and not j
        cnt["both_failed"]+=not(e or p);cnt["both_won"]+=e and p
        cnt["arbiter_P_choices"]+=q["joint_choice"]=="P"
        if e and p:
            delta=q["E_remaining"]-q["P_remaining"];dif.append(delta)
            for k in "EP":err.append(abs(q[k+"_D_hat"]-q[k+"_remaining"]))
            cnt["J_shorter"]+=q["J_remaining"]<q["E_remaining"]
            cnt["P_shorter"]+=delta>0;cnt["E_shorter"]+=delta<0;cnt["equal_length"]+=delta==0
            true=sign(delta);d=sign(q["E_D_hat"]-q["P_D_hat"])
            if true:
                ranks["strict_pairs"]+=1;ranks["D_correct"]+=d==true;ranks["D_tied"]+=d==0
                ranks["P_wrong_D_correct"]+=(true<0 and d==true);ranks["P_and_D_wrong"]+=(true<0 and d==-true)
                ranks["P_wrong_D_tied"]+=(true<0 and d==0)
        for k in "EP":
            risk[k].append((q[k+"_risk"],q[k+"_no_effect"]))
            res[k].append(q[k+"_remaining"] if q[k+"_won"] else None)
        hist[q["historical_order_comparison"]]+=1
    for k in ("P","J"):cnt[k+"_net_vs_E"]=cnt[k+"_rescues"]-cnt[k+"_harms"]
    cnt["J_improvements"]=cnt["J_rescues"]+cnt["J_shorter"]
    for k in ("P_shorter","E_shorter","equal_length","J_shorter"):cnt[k]+=0
    return dict(games=len(rs),counts=dict(cnt),successful_length_differences_E_minus_P=dif,risk={k:risk_metrics(v) for k,v in risk.items()},combined_risk=risk_metrics(risk["E"]+risk["P"]),
        D_on_double_success=dict(n_children=len(err),MAE=sum(err)/len(err) if err else None,**{k:ranks[k] for k in ("strict_pairs","D_correct","D_tied","P_wrong_D_correct","P_and_D_wrong","P_wrong_D_tied")}),old_minimum_order=dict(hist))
def gate(summ,supported):
    m=summ["pi1"]["counts"];n=m["P_shorter"]+m["E_shorter"]
    distance=n>=4;ok=(5*m["P_shorter"]>=3*n) if distance else (m["P_rescues"]>=2 and m["P_net_vs_E"]>=0)
    safe=m["J_net_vs_E"]>=0 and m["J_improvements"]>=2
    stable=summ["pi2"]["counts"]["J_net_vs_E"]> -2
    return dict(eligible_to_run_formal=bool(ok and safe and stable and supported),progress_criterion="shorter_success_distance" if distance else "fallback_rescues",progress_pass=ok,pi1_joint_pass=safe,pi2_no_large_loss=stable,adequate_historical_training=supported)
def evaluate():
    specs=unz(OUT/"controlled_prefix_packets.json.gz");pred={r["pair_id"]:r for r in lines(OUT/"controlled_predictions.jsonl")};episodes=[];proofs=[];rows=[];witness=[]
    oldpairs={r["pair_id"]:r for r in stream(E[9]/"progress_candidate_pairs.jsonl.gz") if r["pair_id"] in pred}
    conds={(s["parent"],s["arms"][a]["command"]) for s in specs for a in "EP"};history={}
    for r in stream(E[8]/"value_dataset.jsonl.gz"):
        k=(r["decision_state_id"],r["actual_dispatched_action"])
        if k in conds:history[k]=r
    for s in specs:
        o=oldpairs[s["pair_id"]];choices=pred[s["pair_id"]];j=choices["joint_choice"];old={};seen={a:defaultdict(list) for a in "EP"};record={}
        for a in "EP":
            h=history[s["parent"],s["arms"][a]["command"]]
            old[a]={tag(c["actual_subsequent_actions_and_feedback"]):c for c in h["distinct_continuations"] if c["terminal_outcome"]}
        for policy in ("pi1","pi2"):
            row=dict(t=s["t"],game_id=s["game_id"],parent=s["parent"],pair_id=s["pair_id"],depth=s["depth"],static_win=s["static_win"],policy=policy,joint_choice=j)
            pair=[]
            for a in "EP":
                path=OUT/"controlled_raw"/policy/f"{s['t']}-{a}.json.gz";ep=unz(path);idx=ep["forced_index"];assert 0<=idx==s["depth"]<20
                actual=ep["trajectory"][idx];post=ep["after_forced"];sub=ep["trajectory"][idx+1:];sc=ep["prediction"]
                assert actual["dispatched"]==sc["dispatched_command"]==s["arms"][a]["command"]
                h=history[s["parent"],actual["dispatched"]];assert actual["environment"]["observation"]==h["observed_immediate_effect"]["raw_environment_observation"] and tag(actual["environment"])==h["observed_immediate_effect"]["receipt_sha256"]
                assert actual["actor_feedback"]==h["observed_immediate_effect"]["visible_observation"]
                seq=[event(r) for r in sub];sha=tag(seq);won=ep["terminal_success"];d=ep["remaining_successful_path_length"];assert d==(len(sub) if won else None)
                if won:seen[a][sha].append(policy);record[a,sha]=seq
                proof=ep["prefix_verification"];proofs.append(dict(**proof,arm=a));pair.append((ep["before_forcing_request"],proof))
                episodes.append(dict(**{k:ep[k] for k in ("t","game_id","parent","pair_id","policy","arm","prediction","terminal_success","termination_reason","remaining_successful_path_length","actual_no_effect_label")},verified_prefix=proof["verified_prefix_hash"],candidate_action=actual["dispatched"],actual_immediate_feedback=event(actual),observed_D_hat=post["D_hat"],subsequent_actions_and_feedback=seq,raw_file=rel(path),raw_sha256=fh(path)))
                for k,v in dict(command=actual["dispatched"],risk=sc["p_no_effect"],score=sc["progress_score"],no_effect=ep["actual_no_effect_label"],won=won,remaining=d,subsequent_actions=len(sub),D_hat=post["D_hat"],stop=ep["termination_reason"],suffix_sha256=sha).items():row[a+"_"+k]=v
            assert pair[0]==pair[1]
            for k in ("won","remaining"):row["J_"+k]=row[j+"_"+k]
            ds=[next(c["D"] for c in [o["A"],o["B"]] if c["action"]==s["arms"][a]["command"]) for a in "EP"]
            row["old_E_min"],row["old_P_min"]=ds
            if None in ds:status="old_pair_unlabelled"
            elif row["E_remaining"] is None or row["P_remaining"] is None:status="controlled_success_missing"
            else:
                b=sign(ds[0]-ds[1]);v=sign(row["E_remaining"]-row["P_remaining"])
                status="maintained" if b==v else "became_equal" if v==0 else "previously_tied_now_strict" if b==0 else "reversed"
            row["historical_order_comparison"]=status;rows.append(row)
        for a in "EP":
            witness.append(dict(t=s["t"],game_id=s["game_id"],pair_id=s["pair_id"],candidate=a,static_win=s["static_win"],old_success_paths={k:dict(continuation_id=c["continuation_id"],path_id=c["observed_path_id"],length=len(c["actual_subsequent_actions_and_feedback"])) for k,c in old[a].items()},
                controlled_success_paths=[dict(signature=k,policies=pol,previously_seen=k in old[a],actual_subsequent_actions_and_feedback=record[a,k]) for k,pol in seen[a].items()],new_distinct_success_paths=len(set(seen[a])-set(old[a])),first_success_witness=not old[a] and bool(seen[a])))
    by={p:summarize([r for r in rows if r["policy"]==p]) for p in ("pi1","pi2")};g=gate(by,get(OUT/"arbitration_model_manifest.json")["supports_evaluation"])
    stamp=lambda r: "P_rescue" if r["P_won"] and not r["E_won"] else "P_harm" if r["E_won"] and not r["P_won"] else ("both_fail" if not r["E_won"] else "P_shorter" if r["P_remaining"]<r["E_remaining"] else "E_shorter" if r["E_remaining"]<r["P_remaining"] else "both_equal")
    cross=Counter((stamp(a),stamp(b)) for a,b in zip(rows[::2],rows[1::2],strict=True))
    jl(OUT/"controlled_execution_episodes.jsonl",episodes);jl(OUT/"prefix_verification.jsonl",proofs);csvout(OUT/"controlled_comparison.csv",rows);jl(OUT/"progress_witness_updates.jsonl",witness)
    summary=dict(policies=by,gate=g,cross_policy_patterns={a+"/"+b:n for (a,b),n in sorted(cross.items())},unique_games=16,conditions=len(episodes),unique_fork_transitions=len(conds),
        witnesses=dict(distinct_controlled_success_suffixes=sum(len(r["controlled_success_paths"]) for r in witness),novel_success_suffixes=sum(r["new_distinct_success_paths"] for r in witness),first_success_candidates=sum(r["first_success_witness"] for r in witness),static_fail_games_with_first_witness=sorted({r["t"] for r in witness if not r["static_win"] and r["first_success_witness"]}),static_fail_games_with_novel_witness=sorted({r["t"] for r in witness if not r["static_win"] and r["new_distinct_success_paths"]})))
    put(OUT/"controlled_summary.json",summary);return summary
if __name__=="__main__":print(evaluate()["gate"],flush=True)

