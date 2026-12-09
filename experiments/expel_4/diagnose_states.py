"""Cross-fit state probabilities. Score only the intervention actually explored for each learning game."""
from collections import Counter,defaultdict
from itertools import combinations
from statistics import mean
from shared4 import OUT,THREE,fh,fix,get,gz,jl,put,tag,ungz
from matching4 import STATE_METHODS,dispatch,query
from measure4 import signal


def training():
    return [dict(id=f["id"],t=f["t"],h=f["h"],slot=f["slot"],comp=f["comp"],label=f["label"]) for f in jl(OUT/"state_feedback.jsonl")]

def diagnose():
    state=get(OUT/"decision_state_manifest.json")["states"]; v=get(THREE/"visible_tasks.json")
    fs={f["t"]:f for f in jl(OUT/"state_feedback.jsonl")}; tr=training()
    geom=ungz(OUT/"learning_geometry.json.gz");ctx=geom["context"]
    jobs=get(THREE/"split_manifest.json")["jobs"]; buckets=defaultdict(list); manifests={}
    for name,j in jobs.items():
        approved=sorted(set(j["train_games"])&set(fs))
        qs=[query(t,1,v[t],ctx[t],state[t]["reached"]) for t in j["test_games"]]
        ans=dispatch(tr,approved,qs,ctx,geom["distances"],STATE_METHODS)
        path=OUT/"state_diagnostic_predictions"/(name+".json.gz");gz(path,ans);manifests[name]=fh(path)
        for p in ans["predictions"]:
            buckets[name if name in ("A","B") else "CV_"+name[0]].append(p)
    fix(OUT/"state_diagnostic_freeze.json",manifests)
    results={}
    for study,qs in sorted(buckets.items()):
        result={}
        for m,_,_,_ in STATE_METHODS:
            cells=[]; arms={k:Counter() for k in ("F","R")}
            for q in qs:
                t=q["t"]; z=q["methods"][m]
                if t in fs:
                    sc=next(s for s in z["scores"] if s["h"]==fs[t]["h"])
                    cells.append((t,sc,fs[t]["label"]))
                for k in arms:
                    h,why=z[k]; arms[k]["games"]+=1
                    if not h: arms[k]["static_known"]+=1
                    elif t in fs and h==fs[t]["h"]:
                        arms[k]["history_observed"]+=1;arms[k]["observed_history_wins"]+=fs[t]["intervention_outcome"]
                    else: arms[k]["history_unobserved"]+=1
            result[m]=dict(directly_observed_predictions=signal(cells),policy_outcome_coverage=arms)
        results[study]=result
    conflict=[]
    for old in get(THREE/"condition_shift.json")["all_same_visible_opposite_sign_groups"]:
        old_t=[z["target"] for z in old]
        reached=[t for t in old_t if state[t]["reached"]]
        conflict.append(dict(old_cases=old,reached=reached,distinct_step3_visible_contexts=len({ctx[t]["D"] for t in reached}),
            actual_same_usage_state_feedback=[fs[t]["id"] for t in reached if t in fs and fs[t]["h"]==old[0]["content"] and old[0]["slot"]==1]))
    grouping=defaultdict(list);exact=defaultdict(list)
    for t,s in state.items():
        if s["reached"]:grouping[ctx[t]["I"]].append(t)
        if t in fs: exact[(ctx[t]["I"],fs[t]["h"],fs[t]["comp"])].append(t)
    rep=[ts for ts in grouping.values() if len(ts)>1]
    same=[ts for ts in exact.values() if len(ts)>1]
    contrary=[ts for ts in same if len({fs[t]["state_delta"] for t in ts})>1]
    put(OUT/"state_diagnostics.json",dict(studies=results,diagnostic_games=len(state),valid_feedback=len(fs),
        repeated_initial_groups=len(rep),repeated_initial_game_pairs=sum(len(list(combinations(ts,2))) for ts in rep),
        changed_progress_groups=sum(len({ctx[t]["D"] for t in ts})>1 for ts in rep),
        different_progress_pairs=sum(ctx[a]["D"]!=ctx[b]["D"] for ts in rep for a,b in combinations(ts,2)),
        same_initial_and_explored_usage_repeated_groups=len(same),different_state_delta_groups=len(contrary),
        distinguishable_by_progress=sum(len({ctx[t]["D"] for t in ts})>1 for ts in contrary),
        previous_opposite_sign_groups=conflict,notes="Unexecuted candidate-state outcomes are unknown. No full policy success rate is computed from sparse development observations."))

if __name__=="__main__": diagnose()
