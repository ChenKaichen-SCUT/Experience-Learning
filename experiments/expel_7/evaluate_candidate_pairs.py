"""Only genuinely observed alternatives or genuinely executed repeated commands enter comparisons."""
from collections import Counter,defaultdict
from itertools import combinations
import numpy as np
from common7 import *
from evaluate_predictions import estimate,paired,normalize,signhalf,MODES
from state_action_encoder import command
def same_action(n,ys,F,trans):
    # Matched pairs within a game require identical normalized action, different visible state, opposite observed labels.
    # A separate cross-game view anchors on the game of the y=1 event and never substitutes for within-game evidence.
    gs=defaultdict(lambda:defaultdict(lambda:[[],[]]));allacts=defaultdict(lambda:[[],[]])
    for i,y in enumerate(ys):
        r=trans[y["transition_id"]];k=command(r["action"]["dispatched_command"]);gs[r["game_id"]][k][y["y"]].append(i);allacts[k][y["y"]].append(i)
    game_rates={m:{} for m in MODES};pool={m:Counter() for m in MODES};crates={m:{} for m in MODES};cross=Counter();cross_n=0;ngames={};stats=[];cases={};ncmd=set()
    fixed=defaultdict(lambda:defaultdict(list));fixed_n=0
    for g,acts in gs.items():
        wins=Counter();ties=Counter();gap=Counter();total=0;cw=Counter();cn=0
        for k,(neg,pos) in acts.items():
            extneg=[v for v in allacts[k][0] if ys[v]["game_id"]!=g]
            if pos and extneg:
                cn+=len(pos)*len(extneg)
                for m in MODES:
                    pp=F[m][0];v=np.sort(pp[extneg]);p=pp[pos];cw[m]+=float(((np.searchsorted(v,p,"left")+np.searchsorted(v,p,"right"))*.5).sum())
            for i in pos:
                for j in neg:
                    a=trans[ys[i]["transition_id"]];b=trans[ys[j]["transition_id"]]
                    if a["state_id"]==b["state_id"]:continue
                    total+=1;ncmd.add(k)
                    same_step=a["decision_step"]==b["decision_step"];new_obs=a["before"]["latest_observation"]!=b["before"]["latest_observation"]
                    fixed_n+=int(same_step and new_obs)
                    for m in MODES:
                        d=float(F[m][0][i]-F[m][0][j]);wins[m]+=d>0;ties[m]+=d==0;gap[m]+=d
                        if same_step and new_obs:fixed[m][g].append(signhalf(d))
                    sc=float(F["M2"][0][i]-F["M2"][0][j]);tie=tag([42,a["transition_id"],b["transition_id"]])
                    checks=[("largest_gap",(-sc,tie)),("smallest_gap",(sc,tie))]
                    if same_step and new_obs:checks.append(("fixed_step_different_observation",(-float(F["M1"][0][i]-F["M1"][0][j]),tie)))
                    for label,key in checks:
                        if label not in cases or key<cases[label][0]:
                            def ex(z,h):return dict(transition_id=z["transition_id"],game=z["t"],before=z["before"],action=z["action"],actual=z["after"],risk={m:float(F[m][0][h]) for m in MODES})
                            cases[label]=(key,dict(case=label,action=k,gap_M2=sc,no_effect=ex(a,i),other=ex(b,j)))
        for m in MODES:
            if total:
                rate=(wins[m]+.5*ties[m])/total;game_rates[m][g]=rate;pool[m].update(dict(pairs=total,correct=wins[m],ties=ties[m],gap=gap[m]))
                stats.append(dict(split=n,game_id=g,method=m,pairs=total,strict_correct=wins[m],ties=ties[m],rate=rate,mean_probability_gap=gap[m]/total))
            if cn:crates[m][g]=cw[m]/cn;cross[m]+=cw[m]
        cross_n+=cn
    result={m:dict(pairs=int(pool[m]["pairs"]),correct=int(pool[m]["correct"]),ties=int(pool[m]["ties"]),all_pair_rate=(pool[m]["correct"]+.5*pool[m]["ties"])/pool[m]["pairs"] if pool[m]["pairs"] else None,mean_probability_gap=pool[m]["gap"]/pool[m]["pairs"] if pool[m]["pairs"] else None,game_equal=estimate(game_rates[m]),cross_game_pairs=cross_n,cross_game_all_pair_rate=cross[m]/cross_n if cross_n else None,cross_game_positive_anchor_mean=sum(crates[m].values())/len(crates[m]) if crates[m] else None) for m in MODES}
    fixed_result={m:dict(pairs=fixed_n,game_equal=estimate({g:sum(v)/len(v) for g,v in fixed[m].items()})) for m in MODES}
    return dict(methods=result,fixed_step_different_current_observation=fixed_result,different_commands_matched=len(ncmd),gains={a+"-"+b:paired(game_rates[a],game_rates[b]) for a,b in (("M2","M0"),("M1","M0"),("M2","M1"))}),stats,[v[1] for v in cases.values()]
def candidates(n,ys,Y,F,trans):
    states=defaultdict(set);rows=[];rv=defaultdict(lambda:defaultdict(Counter));allgames=set();ordering={m:normalize(F[m][1]) for m in MODES};Y=normalize(Y)
    for i,y in enumerate(ys):
        r=trans[y["transition_id"]]
        for pref in {p for _,p in r["provenance"]["episode_prefix"]}:states[r["game_id"],r["state_id"],pref].add(i)
    def side(r):return dict(transition_id=r["transition_id"],input_id=r["input_id"],action=r["action"]["dispatched_command"],y_no_effect=r["y_no_effect"],visible=r["after"]["visible_observation"],receipt_sha256=r["provenance"]["receipt_sha256"])
    for (g,s,pref),indices in sorted(states.items()):
        for i,j in combinations(sorted(indices,key=lambda i:ys[i]["transition_id"]),2):
            A=trans[ys[i]["transition_id"]];B=trans[ys[j]["transition_id"]]
            if A["action"]==B["action"]:continue
            assert A["before"]==B["before"] and A["provenance"]["reset_sha256"]==B["provenance"]["reset_sha256"]
            allgames.add(g);ar,br=side(A),side(B);pid=tag([g,s,pref,ar["transition_id"],br["transition_id"]]);scores={}
            for m in MODES:
                pr=F[m][0];d=dict(p_A=float(pr[i]),p_B=float(pr[j]));cnt=rv[g][m]
                if ar["y_no_effect"]!=br["y_no_effect"]:
                    x=(pr[i]-pr[j])*(ar["y_no_effect"]-br["y_no_effect"]);d["risk_order_score"]=signhalf(x)
                    cnt["effect_n"]+=1;cnt["effect_wins"]+=int(x>0);cnt["effect_ties"]+=int(x==0)
                if ar["visible"]!=br["visible"]:
                    pred=ordering[m];own=float(pred[i]@Y[i]+pred[j]@Y[j]);swap=float(pred[i]@Y[j]+pred[j]@Y[i]);d.update(own_cosine_sum=own,swapped_cosine_sum=swap,observation_score=signhalf(own-swap))
                    cnt["observation_n"]+=1;cnt["observation_wins"]+=int(own>swap);cnt["observation_ties"]+=int(own==swap)
                scores[m]=d
            rows.append(dict(split=n,pair_id=pid,game_id=g,t=A["t"],decision_step=A["decision_step"],state_id=s,verified_prefix_sha256=pref,reset=A["provenance"]["reset_sha256"],A=ar,B=br,scores=scores))
    methods={m:{} for m in MODES};rates={};summary=[];pergame=[]
    for m in MODES:
        for name in ("effect","observation"):
            vals={};win=tie=count=0
            for g in sorted(allgames):
                c=rv[g][m];nn=c[name+"_n"];w=c[name+"_wins"];t=c[name+"_ties"]
                if nn:vals[g]=(w+.5*t)/nn;pergame.append(dict(split=n,game_id=g,method=m,target=name,pairs=nn,correct=w,ties=t,rate=vals[g]))
                win+=w;tie+=t;count+=nn
            rates[m,name]=vals;methods[m][name]=dict(pairs=count,correct=win,ties=tie,all_pair_rate=(win+.5*tie)/count if count else None,game_equal=estimate(vals))
            e=methods[m][name]["game_equal"];summary.append(dict(split=n,method=m,target=name,multi_action_games=len(allgames),all_pairs=len(rows),eligible_games=e["games"],eligible_pairs=count,strict_correct=win,ties=tie,correct_including_half_ties=win+tie*.5,pair_rate=methods[m][name]["all_pair_rate"],game_equal=e["mean"],lower95=e["ci95"][0],upper95=e["ci95"][1]))
    gains={a+"-"+b:{k:paired(rates[a,k],rates[b,k]) for k in ("effect","observation")} for a,b in (("M1","M0"),("M2","M0"),("M2","M1"))}
    return dict(games_with_multiple_actions=len(allgames),all_pairs=len(rows),methods=methods,gains=gains),rows,summary,pergame
