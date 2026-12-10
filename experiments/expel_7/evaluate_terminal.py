"""The original 424 terminal discordances; forecasts are always from the opposite development cohort."""
from collections import defaultdict,Counter
import numpy as np
from common7 import *
from evaluate_predictions import signhalf,estimate,MODES
def evaluate(contrasts,episodes,trans,pred):
    ep={e["episode_hash"]:e for e in episodes};rows=[];cells=Counter()
    for c in contrasts:
        t=c["source_target"];n=c["decision_step"];g=c["source_game_id"];s="V_U" if t[0]=="U" else "U_V"
        def lookup(side,win):
            ref=side+"_episode_ref";branch=c["branch_"+side];keys={ep[o[ref]["episode_sha256"]]["transitions"][n-1] for o in c["origins"]}
            assert len(keys)==1;k=keys.pop();r=trans[k];assert r["game_id"]==g and r["before"]["latest_observation"]==c["decision_visible_state"] and branch["first_different_action"]==r["action"]["dispatched_command"] and r["after"]["visible_observation"]==branch["immediate_visible_feedback"] and r["after"]["raw_environment_observation"]==branch["immediate_environment_observation"]
            assert r["provenance"]["receipt_sha256"]==branch["environment_receipt_hashes"][0] and r["provenance"]["reset_sha256"]==c["prefix_verification"]["initial_sha256"]
            for o in c["origins"]:
                e=ep[o[ref]["episode_sha256"]];assert e["success"]==win and [trans[z]["provenance"]["receipt_sha256"] for z in e["transitions"][:n-1]]==c["prefix_verification"]["shared_full_receipt_hashes"]
            return r
        a=lookup("success",True);b=lookup("failure",False);assert a["state_id"]==b["state_id"]
        ya,yb=a["y_no_effect"],b["y_no_effect"];cell=("both_no_effect" if ya else "neither_no_effect") if ya==yb else "success_only_no_effect" if ya else "failure_only_no_effect";cells[cell]+=1
        ms={}
        for m in MODES:
            pa=pred[s,m,a["input_id"]];pb=pred[s,m,b["input_id"]]
            ms[m]=dict(p_success_branch=pa,p_failure_branch=pb,lower_predicted_risk_selects_terminal_success=signhalf(pb-pa),both_immediate_classifications_correct=(int(pa>=.5)==ya and int(pb>=.5)==yb),immediate_order_score=signhalf((pa-pb)*(ya-yb)) if ya!=yb else None,mean_brier=((pa-ya)**2+(pb-yb)**2)*.5)
        rows.append(dict(contrast_id=c["contrast_id"],game_id=g,t=t,step=n,success_transition=a["transition_id"],failure_transition=b["transition_id"],cell=cell,models=ms))
    sums={}
    for m in MODES:
        out={}
        for name,subset in [("all",rows),("both_binary_predictions_correct",[r for r in rows if r["models"][m]["both_immediate_classifications_correct"]]),("at_least_one_binary_wrong",[r for r in rows if not r["models"][m]["both_immediate_classifications_correct"]]),("observed_binary_tie",[r for r in rows if r["cell"] in ("both_no_effect","neither_no_effect")]),("immediate_order_correct",[r for r in rows if r["models"][m]["immediate_order_score"]==1.])]:
            vals=[r["models"][m]["lower_predicted_risk_selects_terminal_success"] for r in subset];by=defaultdict(list)
            for r,v in zip(subset,vals):by[r["game_id"]].append(v)
            out[name]=dict(n=len(vals),correct=vals.count(1.),ties=vals.count(.5),pair_rate=sum(vals)/len(vals) if vals else None,game_equal=estimate({k:sum(v)/len(v) for k,v in by.items()}),mean_brier=float(np.mean([r["models"][m]["mean_brier"] for r in subset])) if vals else None)
        sums[m]=out
    return dict(n=len(rows),games=len({r["game_id"] for r in rows}),cells=dict(cells),methods=sums),rows
