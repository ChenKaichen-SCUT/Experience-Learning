"""Registered progression checks and post-forecast failure evidence, never used by learners."""
from collections import Counter
from common8 import *

def gates(metrics):
    d=metrics["directions"]; rank=lambda s,k="all_unequal":d[s]["ranking"][k]
    primary=rank("UV_N"); ans={}
    for m in ("V","J"):
        a=primary["methods"][m]["game_equal"]; delta=primary["deltas"][m+"-E"]
        dev={s:(rank(s)["deltas"][m+"-E"]["ci95"][1]<0 or rank(s)["methods"][m]["game_equal"]["ci95"][1]<.5)
             for s in ("U_V","V_U")}
        tests=dict(reaches_60=a["mean"]>=.6,above_random_lower95=a["ci95"][0]>.5,
                   paired_gain_over_E_lower95=delta["ci95"][0]>0,no_reliable_development_reversal=not any(dev.values()))
        ans[m]=dict(tests=tests,passes=all(tests.values()),development_reversal=dev)
    dj=primary["deltas"]["J-V"]; same=rank("UV_N","same_immediate")["deltas"]["J-V"]
    checks=dict(material_2pp=dj["mean"]>=.02,positive_paired_lower95=dj["ci95"][0]>0,
                no_clear_same_effect_deterioration=not (same["mean"]<=-.02 and same["ci95"][1]<0))
    ans["complementarity"]=dict(tests=checks,passes=all(checks.values()))
    ans["supports_separately_registering_online_pilot"]=ans["V"]["passes"] or ans["J"]["passes"]
    ans["online_runs_launched"]=0
    return ans

def investigations(pairs,rows):
    from evaluate_value_ranking import distribution
    tab={r["condition_id"]:r for r in rows}
    ps=[r for r in pairs if r["split"]=="UV_N" and r["truth_order_A_minus_B"]]
    def margin(r,m): return (r["A_"+m]-r["B_"+m])*r["truth_order_A_minus_B"]
    def sparse(r): return min(r["A_min_command_games"],r["B_min_command_games"])==0
    def ex(r):
        cases={}
        for key in ("A","B"):
            z=tab[r[key+"_condition"]]; paths={}
            for c in z["distinct_continuations"]:
                k="success" if c["terminal_outcome"] else "failure"
                if k not in paths:
                    paths[k]={k2:c[k2] for k2 in ("continuation_id","observed_path_id","actual_subsequent_actions_and_feedback",
                                                  "termination_reasons","source_episode_hashes")}
            cases[key]=dict(action=z["actual_dispatched_action"],immediate=z["observed_immediate_effect"],
                successful_tails=z["observed_success_count"],failed_tails=z["observed_failure_count"],
                sample_real_tails=paths)
        return dict(pair=r,visible_state=tab[r["A_condition"]]["visible_state"],branches=cases)
    categories={
        "strongest_V_error":(lambda r:r["V_credit"]==0,lambda r:margin(r,"V")),
        "strongest_J_error":(lambda r:r["J_credit"]==0,lambda r:margin(r,"J")),
        "mixed_J_error":(lambda r:r["mixed"] and r["J_credit"]==0,lambda r:margin(r,"J")),
        "same_feedback_J_correct":(lambda r:r["effect_stratum"]!="different" and r["J_credit"]==1,lambda r:-margin(r,"J")),
        "J_correct_V_wrong":(lambda r:r["J_credit"]==1 and r["V_credit"]==0,lambda r:margin(r,"V")-margin(r,"J")),
        "V_correct_J_wrong":(lambda r:r["J_credit"]==0 and r["V_credit"]==1,lambda r:margin(r,"J")-margin(r,"V")),
        "missing_conditional_command_support_J_wrong":(lambda r:sparse(r) and r["J_credit"]==0,lambda r:margin(r,"J")),
        "closest_M2_pair_V_wrong":(lambda r:r["V_credit"]==0,lambda r:r["distance_M2"]),
        "weakly_observed_both_wrong":(lambda r:r["singleton"] and r["J_credit"]==r["V_credit"]==0,lambda r:margin(r,"J"))}
    selected={}
    for k,(pred,sortkey) in categories.items():
        pool=[r for r in ps if pred(r)]
        if pool: selected[k]=ex(min(pool,key=lambda r:(sortkey(r),r["pair_id"])))
    evidence={}
    for k,fn in dict(all=lambda r:True,mixed=lambda r:r["mixed"],singleton=lambda r:r["singleton"],
                     missing_exact_command_for_a_conditional_head=sparse,
                     both_commands_seen_in_both_heads=lambda r:not sparse(r),
                     below_train_p05_for_a_head=lambda r:r["A_any_low_similarity"] or r["B_any_low_similarity"],
                     both_feedback_other=lambda r:r["effect_stratum"]=="both_other").items():
        xs=[r for r in ps if fn(r)]
        evidence[k]=dict(pairs=len(xs),games=len({r["game_id"] for r in xs}),
            errors={m:sum(r[m+"_credit"]==0 for r in xs) for m in METHODS})
    distance={}
    for m in METHODS:
        distance[m]={}
        for key,sc in (("wrong",0),("right",1),("tie",.5)):
            vec=[r["distance_M2"] for r in ps if r[m+"_credit"]==sc]
            distance[m][key]=dict(n=len(vec),distribution=distribution(vec) if vec else None)
    return dict(selected_cases=selected,stratified_counts=evidence,pair_representation_distances=distance,
        eligible_exact_M2_collisions=sum(r["distance_M2"]==0 for r in ps),
        reason_for_limits="Observed support, distinct tails and frozen-map distances describe cases. They do not identify how a different policy, representation or an unexecuted action would have behaved.")
