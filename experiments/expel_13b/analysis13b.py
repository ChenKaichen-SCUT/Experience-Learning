"""Post-seal paired comparisons and descriptive failure coding from actual observations."""
from collections import Counter,defaultdict
from common13b import *
import analyze13 as parent
from costs13 import compute as parent_costs
from cohort13 import IDENTITY, semantic_key

def costs():
    result=parent_costs()
    coverage=get(OUT/"revised_coverage_diagnostics.json")
    assert coverage["new_screening_resets"]==0
    result["screening_resets"]=0
    result["reused_screen_receipts"]=coverage["prior_reset_receipts"]
    result["reused_screen_receipts_by_study"]=coverage["origins"]
    result["archived_reselection_seconds"]=result.pop("screen_seconds")
    result["formal_successful_collection_seconds"]=result["formal_collection_seconds"]
    attempts=lines(OUT/"attempt_times.jsonl")
    result["formal_collection_seconds"]=sum(r["seconds"] for r in attempts)
    result["formal_invocations"]=len(attempts)
    result["total_measured_execution_seconds"]=sum(result[key] for key in ("archived_reselection_seconds","formal_collection_seconds","post_A_seconds"))
    result["total_time_scope"]="Non-overlapping wall time for archived re-selection, all collection invocations and post-seal A scoring. Per-operation times are nested."
    for arm in ARMS:
        view=result["by_arm"][arm]
        view["environment_action_seconds"]=sum(step["environment_seconds"] for g in games() for step in unz(episode_path(g["task_id"],arm))["trajectory"])
    return result

def event(row):
    return dict(step=row["step"],actual=row["actual"],original=row["original_dispatched_action"],p_original=row["original_risk"],
                candidate=row["alternative_dispatched_action"],p_candidate=row["alternative_risk"],replacement=row["replacement_accepted"],
                decision=row["decision_reason"])

def longest_run(flags):
    current=best=0
    for flag in flags:
        current=current+1 if flag else 0
        best=max(current,best)
    return best

def diagnostics(tasks,rows,forks,matches):
    by=defaultdict(list)
    for row in rows:by[row["t"],row["arm"]].append(row)
    games_by_id={g["task_id"]:g for g in games()}
    codes=defaultdict(lambda:defaultdict(list));failure_rows=[];case_rows=[]
    for task in tasks:
        t=task["t"];g=games_by_id[t]
        for arm in ARMS:
            if task[arm+"_won"]:continue
            path=by[t,arm];available=[r for r in path if r["original_risk"] is not None]
            trigger=[r for r in path if r["intervention_triggered"]]
            accepted=[r for r in path if r["replacement_accepted"]]
            seen={g["official_task"].rpartition("\n\n")[0]};novel=[]
            for r in path:
                a=r["actual"]
                if a["visible"] not in seen and not a["explicit_no_effect"]:novel.append(r["step"])
                seen.add(a["visible"])
            all_low=bool(path) and len(available)==len(path) and all(r["original_risk"]<.5 for r in path)
            flags=dict(all_original_actions_low=all_low,
                       no_trigger=(not trigger if arm!="A" else None),
                       trigger_without_distinct_candidate=(any(not r["valid_distinct"] for r in trigger) if arm!="A" else None),
                       distinct_candidate_rejected=(any(r["valid_distinct"] and not r["replacement_accepted"] for r in trigger) if arm!="A" else None),
                       replacement_received_no_effect=(any(r["actual"]["explicit_no_effect"] for r in accepted) if arm!="A" else None),
                       new_non_no_effect_observation=bool(novel),
                       budget_exhausted=task[arm+"_stop"]=="max_steps",
                       budget_exhausted_without_explicit_no_effect=task[arm+"_stop"]=="max_steps" and not any(r["actual"]["explicit_no_effect"] for r in path))
            for k,value in flags.items():
                if value:codes[arm][k].append(t)
            failure_rows.append(dict(t=t,arm=arm,stop=task[arm+"_stop"],steps=len(path),flags=flags,
                high_risk_steps=[r["step"] for r in available if r["original_risk"]>=.5],
                replacement_steps=[r["step"] for r in accepted],new_normal_feedback_steps=novel,
                longest_low_risk_normal_feedback_run=longest_run(r["original_risk"] is not None and r["original_risk"]<.5 and not r["actual"]["explicit_no_effect"] for r in path),
                explicit_no_effect_steps=[r["step"] for r in path if r["actual"]["explicit_no_effect"]]))
        outcomes={a:bool(task[a+"_won"]) for a in ARMS}
        path_forks={}
        for f in forks:
            if f["t"]!=t:continue
            key=f["left"]+"-"+f["right"];change=f["first_fork"]
            path_forks[key]=None
            if change:
                i=change["step"]-1
                left,right=f["left"],f["right"]
                lx,rx=by[t,left][i],by[t,right][i]
                path_forks[key]=dict(step=i+1,visible_state=lx["visible_state_before"],left=event(lx),right=event(rx),
                    different_raw_feedback=lx["actual"]["raw"]!=rx["actual"]["raw"],different_visible_feedback=lx["actual"]["visible"]!=rx["actual"]["visible"],
                    left_prior_dispatch=by[t,left][i-1]["actual"]["dispatched"] if i else None,
                    right_prior_dispatch=by[t,right][i-1]["actual"]["dispatched"] if i else None,
                    left_won=outcomes[left],right_won=outcomes[right])
        if len(set(outcomes.values()))>1:
            ep=unz(episode_path(t,"C"))
            decisions=[]
            for d in ep["decisions"]:
                if not d["intervention_triggered"]:continue
                sources=d["alternative"].get("sources",[])
                shown=[dict(state=s["state_id"],game=s["source_game_id"],action=c["actual_action"],feedback=c["actual_feedback"])
                       for s in sources for c in s["evidence"]["observed_choices"]]
                candidate=d["alternative_dispatched_action"]
                same=[item for item in shown if candidate and item["action"].casefold().split()==candidate.casefold().split()]
                decisions.append(dict(step=d["decision_step"],source_states=[s["state_id"] for s in sources],candidate=candidate,
                    action=d["final_dispatched_action"],accepted=d["replacement_accepted"],displayed_choices=shown,verbatim_action_matches=same))
            case_rows.append(dict(t=t,goal=g["official_task"].rpartition("\n\n")[-1],outcomes=outcomes,family=g["task_type"],
                opening=g["opening_sha256"],learning_opening_overlap=bool(g["learning_games_with_same_opening"]),first_forks=path_forks,
                histories={a:[event(x) for x in by[t,a]] for a in ARMS},C_shown_evidence=decisions))
    overlap={}
    for key,belongs in (("learning_opening_overlap",True),("outside_learning_openings",False)):
        group=[r for r in tasks if bool(games_by_id[r["t"]]["learning_games_with_same_opening"])==belongs]
        overlap[key]=dict(games=len(group),wins={a:sum(r[a+"_won"] for r in group) for a in ARMS},
                          comparisons={b+"-"+a:parent.aggregate_pair(group,a,b) for a,b in parent.PAIRS})
    states={}
    for label,field in (("valid_distinct","valid_distinct"),("accepted","replacement_accepted")):
        states[label]=dict(both=sum(bool(r["left"][field]) and bool(r["right"][field]) for r in matches),
            B_only=sum(bool(r["left"][field]) and not r["right"][field] for r in matches),
            C_only=sum(not r["left"][field] and bool(r["right"][field]) for r in matches),
            neither=sum(not(r["left"][field] or r["right"][field]) for r in matches))
    states["actual_non_no_effect"]={a:sum(not r[side]["actual"]["explicit_no_effect"] for r in matches) for a,side in (("B","left"),("C","right"))}
    states["matched_trigger_count"]=len(matches)
    bc_forks=[f for f in forks if (f["left"],f["right"])==("B","C") and f["first_fork"]]
    divergence=dict(games=len(bc_forks),
        different_raw_feedback=sum(f["first_fork"]["left"]["actual"]["raw"]!=f["first_fork"]["right"]["actual"]["raw"] for f in bc_forks),
        both_explicit_no_effect=sum(all(f["first_fork"][k]["actual"]["explicit_no_effect"] for k in ("left","right")) for f in bc_forks),
        different_terminal_won=sum(f["left_won"]!=f["right_won"] for f in bc_forks))
    scope="Observable, overlapping categories on unsuccessful paths. A risk is post-hoc. Normal or novel feedback is not a task-progress label."
    admitted=[r for r in stream(OUT/"revised_screening_inventory.jsonl.gz") if r["eligible_under_revised_protocol"]]
    def distinct(group):
        return {**{k:len({r[k] for r in group}) for k in IDENTITY},
                "full_visible_task":len({r["official_task"] for r in group}),
                "semantic_room_goal":len({semantic_key(r["path"],r["official_task"]) for r in group})}
    internal=dict(eligible_records=len(admitted),distinct_in_eligible_pool=distinct(admitted),distinct_in_final_roster=distinct(games()))
    return failure_rows,case_rows,dict(scope=scope,internal_deduplication=internal,failed_games={a:sum(not r[a+"_won"] for r in tasks) for a in ARMS},overlapping_failure_groups=codes,
                             opening_overlap_subsets=overlap,strict_state_generation=states,first_BC_action_divergence=divergence)

def analyze():
    parent.HERE=STUDY
    parent.write()
    tasks,_,rows,forks,matches,_,_,_,metrics=parent.build()
    failed,cases,summary=diagnostics(tasks,rows,forks,matches)
    gzrows(OUT/"failure_observations.jsonl.gz",failed)
    gzrows(OUT/"discordant_case_evidence.jsonl.gz",cases)
    put(OUT/"diagnostic_summary.json",summary)
    put(OUT/"cost_summary.json",costs())
    csvout(OUT/"opening_sensitivity.csv",opening_rows(tasks,metrics))

def opening_rows(tasks,metrics):
    table=metrics["subsets"]["opening"]
    rows=[]
    for opening,entry in sorted(table.items()):
        group=[t for t in tasks if t["opening"]==opening]
        row=dict(opening_sha256=opening,games=entry["games"],task_ids=" ".join(t["t"] for t in group))
        for arm in ARMS:row[arm+"_wins"]=entry["wins"][arm]
        for a,b in parent.PAIRS:
            pair=b+"-"+a
            row[pair+"_net"]=entry["net"][pair]
            outside=entry["leave_out"][pair]
            row[pair+"_outside_net"]=outside["net"]
            row[pair+"_outside_rate_difference"]=outside["delta"]
        rows.append(row)
    return rows
