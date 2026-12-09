"""Post-outcome comparison of registered policies. This module never returns data to a selector."""
from collections import Counter,defaultdict
from statistics import median
from shared4 import OUT,get,jl,put,tag,ungz
from measure4 import category

def summarize():
    plan=get(OUT/"formal_execution_plan.json")["roster"]
    decisions={p["t"]:p for p in jl(OUT/"dynamic_selection_predictions.jsonl")}
    ix={(e["t"],e["condition"]):e for e in jl(OUT/"dynamic_evaluation_episodes.jsonl")}
    def index(t,a):return ix[t,plan[t]["aliases"][a]]
    def pointer(t,a):
        e=index(t,a);return {k:e[k] for k in ("condition","file","success","ending","episode_sha256")}
    def example(t,left,right):
        a,b=pointer(t,left),pointer(t,right)
        def episode(e):
            z=ungz(OUT/e["file"]);return z.get("episode",z)
        u,v=episode(a),episode(b)
        def digest(s):return (s["dispatched"],s["actor_feedback"],tag(s["environment"]))
        n=0
        for p,q in zip(u["trajectory"],v["trajectory"]):
            if digest(p)!=digest(q):break
            n+=1
        def show(e):
            return {k:e["trajectory"][n][k] for k in ("step","dispatched","actor_feedback")} if n<len(e["trajectory"]) else None
        return dict(t=t,game_id=u["game_id"],left=a,right=b,identical_initial_environment=tag(u["initial"])==tag(v["initial"]),
                    common_dispatched_and_feedback_steps=n,left_next_visible_step=show(u),right_next_visible_step=show(v))
    r={}
    for left,right in (("D4F","D3F"),("D4F","D1"),("D4F","D5"),("D4R","D4F"),("D4R","Matched-R"),("D4R","B1"),("D4R","B2")):
        groups=defaultdict(list)
        for t in sorted(plan):
            groups[category(index(t,right)["success"],index(t,left)["success"])].append(t)
        r[left+"-"+right]=dict(outcomes={k:groups[k] for k in ("gain","loss","both_win","both_fail")},
            first_discordant_in_id_order={k:example(groups[k][0],left,right) for k in ("gain","loss") if groups[k]})
    n=known=ties=zero=uncertain=small=changed=changed_games=equal_top=unique_best=0
    effective=[];support=[];dist=[]; reasons=Counter(); by_size=Counter(); degree=Counter()
    for t,p in sorted(decisions.items()):
        initial,live=(p["methods"][k] for k in ("I-Local5","D-Local5"))
        a={s["h"]:s for s in initial["scores"]};d={s["h"]:s for s in live["scores"]}
        assert a.keys()==d.keys()
        diff=[h for h in a if set(a[h]["feedback_ids"])!=set(d[h]["feedback_ids"])]
        changed+=len(diff);changed_games+=bool(diff)
        scored=[z for z in d.values() if z["utility"] is not None]
        n+=len(d);known+=len(scored);by_size[len(scored)]+=1
        if scored:
            best=max(z["utility"] for z in scored)
            if sum(z["utility"]==best for z in scored)>1:equal_top+=1
            else:unique_best+=1
        reasons[plan[t]["actions"]["D4R"][1]]+=1
        for z in scored:
            s=z["support_count"];degree[s]+=1;support.append(s);dist.append(z["neighbor_distances"][0]);effective.append(z["ess"])
            small+=s<5;ties+=z["used_tied_at_boundary"]<z["available_tied_at_boundary"];zero+=z["utility"]==0
            uncertain+=max(z["p"])<=0.5
    fb=jl(OUT/"state_feedback.jsonl");occ=Counter((f["h"],f["comp"],f["slot"]) for f in fb)
    ends=Counter(ungz(OUT/f["intervention_episode_ref"]["file"])["termination_reason"] for f in fb)
    out=dict(registered_game_contrasts=r,learning=dict(observed_uses=len(fb),distinct_games=len(set(f["t"] for f in fb)),
             observed_usage_keys=len(occ),distinct_observed_contents=len(set(f["h"] for f in fb)),outcomes=dict(Counter(f["label"] for f in fb)),
             endings=dict(ends),feedbacks_per_usage_key=dict(sorted(Counter(occ.values()).items()))),
         formal_decisions=dict(games=len(plan),candidate_cells_at_reached_states=n,with_support=known,unknown=n-known,under_five_observations=small,
             exactly_zero_expected_utility=zero,uncertain_events_max_four_class_probability_le_half=uncertain,
             nearest_set_changed_cells=changed,nearest_set_changed_games=changed_games,cut_distance_ties=ties,
             equal_best_games=equal_top,unique_best_games=unique_best,median_support=median(support) if support else None,
             median_effective_feedback=median(effective) if effective else None,median_nearest_distance=median(dist) if dist else None,
             support_count_distribution=dict(sorted(degree.items())),known_candidates_per_game=dict(sorted(by_size.items())),D4R_reasons=dict(reasons)),
         scope="Post-outcome audit. Case IDs are exhaustive for each paired contrast. The example for each discordant direction is the first sorted ID. Candidate coverage includes every formal candidate with a live decision, including unexecuted candidates. No new outcomes are imputed.")
    put(OUT/"failure_evidence.json",out)
    return out

if __name__=="__main__":summarize()
