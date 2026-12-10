"""Predeclared progression tests and reproducible post-forecast case selection."""
from common9 import *

def gates(result,audit):
    def valid(stat):return stat["mean"] is not None and stat["mean"]>=.60 and stat["ci95"][0]>.50
    main=result["UV_N"];d=main["state"]["ranking"]["same_depth_nonterminal"]["methods"]["D_hat"]["game_equal"]
    p=main["progress"]["ranking"]["all"]["methods"]["P"]["game_equal"];normal=main["progress"]["ranking"]["both_other"]
    q=normal["methods"]["P"]["game_equal"];inc=normal["differences"]["P-E"]
    dev={}
    for s in ("U_V","V_U"):
        z=result[s];dev[s]=dict(P_all_reversed=z["progress"]["ranking"]["all"]["methods"]["P"]["game_equal"]["ci95"][1]<.5,
            D_nonterminal_reversed=z["state"]["ranking"]["same_depth_nonterminal"]["methods"]["D_hat"]["game_equal"]["ci95"][1]<.5,
            P_both_other_reversed=z["progress"]["ranking"]["both_other"]["methods"]["P"]["game_equal"]["ci95"][1]<.5)
    criteria=dict(coverage=audit["phase_C"]["training_permitted"],state_nonterminal=valid(d),pre_action=valid(p),
        incremental_both_other=q["mean"]>=.6 and inc["mean"]>0 and inc["ci95"][0]>0,
        no_development_reverse=not any(x["P_all_reversed"] for x in dev.values()))
    st=get(OUT/"progress_label_stability.json")["cohorts"]["N"]["original_unequal"]
    return dict(criteria=criteria,all_numerical_gates=all(criteria.values()),development=dev,
        both_other_point_condition=q["mean"]>=.6 and inc["mean"]>0,N_both_repeated=st["both_repeated"],
        N_disjoint_half_outcomes=st["split_halves"],online_runs=0)

def failures(graph,nodes,edges,ps,rows,state_pairs,pred):
    path_ref=unique_dict(lines(OUT/"witness_paths.jsonl.gz"),"path_id");ns={n["state_id"]:n for n in nodes}
    pp={r["pair_id"]:r for r in ps};byedge={(e["state_before"],e["state_after"]):e for e in edges}
    def witness(w):
        p=path_ref[w["path_id"]];chain=p["state_ids"][p["actions"]-w["length"]:]
        return dict(path_id=p["path_id"],remaining=w["length"],success_anchor=p["terminal_state_id"],
            source_receipt_refs=p["source_receipt_refs"],
            continuation=[dict(action=e["action"],feedback=e["actual_feedback"]["visible_observation"],receipt=e["actual_feedback"]["receipt_sha256"])
                          for a,b in zip(chain,chain[1:]) for e in [byedge[a,b]]])
    def pair(r):
        original=pp[r["pair_id"]];w={}
        for k in "AB":
            x=original[k];w[k]=dict(immediate=byedge[original["parent"],x["child"]]["actual_feedback"],
                win_lengths=[v["length"] for v in x["success_witnesses"]],shortest=witness(x["success_witnesses"][0]) if x["success_witnesses"] else None,
                observed_child_D_hat=pred[x["child"]]["D_hat"])
        return dict(pair=r,parent_visible=graph[r["parent"]]["before_state"],branches=w)
    n=[r for r in rows if r["split"]=="UV_N" and r["actual_gap"]];cases={}
    def margin(r):return r["predicted_gap"]*(1 if r["actual_gap"]>0 else -1)
    for name,fn,key in [
        ("largest_P_reversal",lambda r:r["P_credit"]==0,margin),
        ("both_other_P_right_E_wrong",lambda r:r["feedback_stratum"]=="both_other" and r["P_credit"]==1 and r["E_credit"]==0,lambda r:-margin(r)),
        ("both_other_P_wrong_E_right",lambda r:r["feedback_stratum"]=="both_other" and r["P_credit"]==0 and r["E_credit"]==1,margin),
        ("observed_D_right_unexecuted_P_wrong",lambda r:r["P_credit"]==0 and
         (pred[r["B_child"]]["D_hat"]-pred[r["A_child"]]["D_hat"])*r["actual_gap"]>0,margin)]:
        pool=[r for r in n if fn(r)]
        if pool:cases[name]=pair(min(pool,key=lambda r:(key(r),r["pair_id"])))
    sts=[r for r in state_pairs if r["split"]=="UV_N" and r["nonterminal"] and r["D_hat_credit"]==0]
    bad=min(sts,key=lambda r:(-abs(r["A_hat"]-r["B_hat"]),r["A_state"],r["B_state"])) if sts else None
    state_case=None
    if bad:
        state_case=dict(comparison=bad,states={k:dict(visible=graph[bad[k+"_state"]]["before_state"],
            shortest=witness(dict(path_id=ns[bad[k+"_state"]]["success_witnesses"][0]["path_id"],length=bad[k+"_D"]))) for k in "AB"})
    plus=next((e for e in edges if e["t"].startswith("N") and e["no_effect"] and e["progress_delta"]==1
               and len(e["child_success_witnesses"])==1),None)
    nofx=dict(edge=plus,visible=graph[plus["state_before"]]["before_state"],
        shortest=witness(dict(path_id=plus["child_success_witnesses"][0],length=plus["D_after"]))) if plus else None
    sens=lines(OUT/"witness_sensitivity.jsonl.gz")
    rev=next((r for r in sens if "reversed" in (r["remove_A"],r["remove_B"],r["remove_both"],r["split_half_status"])),None)
    return dict(main_selected=cases,nonterminal_state_reversal=state_case,no_effect_plus_one=nofx,
        repeat_witness_reversal=dict(audit=rev,pair=pp[rev["pair_id"]]) if rev else None)
