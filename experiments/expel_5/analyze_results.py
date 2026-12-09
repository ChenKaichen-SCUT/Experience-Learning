"""Open A/B/C outcomes after the complete frozen batch. All statistics use games as units."""
from collections import Counter,defaultdict
from statistics import mean,median
from common5 import *

def coverage4():
    p=get(E4/"formal_execution_plan.json")["roster"];ep=jl(E4/"dynamic_evaluation_episodes.jsonl");ix={(e["t"],e["condition"]):e for e in ep}
    f={};counts=Counter()
    for t,j in p.items():
        a=ix[t,j["aliases"]["B1"]]["success"]
        hist=[x["success"] for x in ep if x["t"]==t and x["kind"]=="history_suffix"]
        cat="static_win" if a else ("an_observed_history_won" if any(hist) else "all_tested_histories_failed" if hist else "no_tested_history")
        f[t]=cat;counts[cat]+=1
    return dict(counts=dict(counts),observed_union=counts["static_win"]+counts["an_observed_history_won"],distinct_conditions=len(ep)),f
def response_cost(r):
    b=r["receipt"]["response"];e=r["receipt"]
    k=costs([])
    if b is not None:k.update(requests=1,responses=1,input_tokens=b["usage"]["prompt_tokens"],output_tokens=b["usage"]["completion_tokens"])
    elif r["fault"]!="interrupted_unreceipted":k.update(requests=1,refused_input_tokens=e.get("input_tokens",0))
    return k
def total(items):
    them=list(items);return {k:sum(v[k] for v in them) for k in costs([])}
def cepisode(out,e):
    p=ROOT/e["file"] if e["mode"]=="reused_B" else out/e["file"];return ungz(p)["episode"]
def analyze(batch="pilot",write=True):
    from statistics3 import Bootstrap
    out=batch_dir(batch);ro=manifest(batch); old,class4=coverage4()
    keyed=lambda name:{r["t"]:r for r in jl(out/name)}
    qs=keyed("extraction_requests.jsonl");ex=keyed("extraction_results.jsonl");ls=keyed("local_experiences.jsonl");episodes=keyed("local_evaluation_episodes.jsonl")
    assert set(qs)==set(ex)==set(ls)==set(episodes)=={r["t"] for r in ro}
    rows=[];fb=[];detail=[];groups=defaultdict(list);actor_seconds=0;source_count=Counter();a_cost=[];b_cost=[]
    for item in ro:
        t=item["t"];q=qs[t];x=ex[t];l=ls[t];e=episodes[t];source=src(item["source"]);z=cepisode(out,e)
        a,b=[ungz(E4/item[k]["file"])["episode"] for k in ("A","B")]
        a_cost.append(a["path_cost"]);b_cost.append(b["path_cost"])
        aw,bw,cw=map(int,(a["success"],b["success"],z["success"]));assert cw==e["success"]
        pat=f"{aw}{bw}{cw}";groups[pat].append(t);source_count[item["source"]]+=1
        if e["mode"]=="new_local":actor_seconds+=sum(c["seconds"] for c in z["model_calls"][z["prefix_calls"]:])+sum(c["receipt"]["seconds"] for c in z["refused_requests"])
        def nextact(ep):return ep["trajectory"][3]["dispatched"] if len(ep["trajectory"])>3 else None
        def newmessages(ep):return [c["parsed_message"] for c in ep["model_calls"][ep["prefix_calls"]:] if c["step"]==4]
        prop=next((s["text"] for s in q["current"]["proposed_decision"] if s["type"]=="action"),None)
        pp=prop.removeprefix("> ").strip() if prop is not None else None
        sameact=lambda u,v:u is not None and v is not None and u.casefold()==v.casefold()
        rr=sources()[item["source"]]["trajectory"]; match_full=[i for i,s in enumerate(rr,1) if sameact(pp,s["action"])]
        match_exposed=[i for i in match_full if not l["start_step"] or l["start_step"]<=i<=l["end_step"]]
        row=dict(t=t,game_id=item["game_id"],source=item["source"],A=aw,B=bw,C=cw,C_minus_A=cw-aw,C_minus_B=cw-bw,ABC=pat,
            status=l["status"],execution=e["mode"],start=l["start_step"],end=l["end_step"],source_steps=l["original_steps"],delivered_steps=l["delivered_steps"],
            full_tokens=l["original_tokens"],delivered_tokens=l["delivered_tokens"],has_proposal_action=int(q["actual_proposal_action"]),
            proposal_action_in_source=int(bool(match_full)),proposal_action_in_presented=int(bool(match_exposed)),
            B_next_action=nextact(b),C_next_action=nextact(z),fourth_dispatched_changed=int(nextact(b)!=nextact(z)),fourth_model_messages_changed=int(newmessages(b)!=newmessages(z)),
            old_history_coverage=class4[t],A_ending=a["termination_reason"],B_ending=b["termination_reason"],C_ending=z["termination_reason"],
            A_file=item["A"]["file"],B_file=item["B"]["file"],C_file=e["file"],C_sha256=e["episode_sha256"])
        rows.append(row)
        fb.append(dict(t=t,game_id=item["game_id"],target_task_context=q["current"],decision_state=item["prefix_sha256"],proposed_decision=q["current"]["proposed_decision"],
          source_experience_id=item["source"],source_experience_hash=l["source_sha256"],selected_start_step=l["start_step"],selected_end_step=l["end_step"],
          selected_content_hash=l["selected_content_sha256"],extraction_model_output=x["model_output"],extraction_status=l["status"],static_outcome=aw,full_experience_outcome=bw,
          local_experience_outcome=cw,local_vs_static_delta=cw-aw,local_vs_full_delta=cw-bw,A_ref=item["A"],B_ref=item["B"],C_ref=e["file"],C_hash=e["episode_sha256"]))
        detail.append(dict(t=t,source=item["source"],current_task=q["current"]["current_task"],latest_observation=q["current"]["latest_observation"],proposal=prop,
            model_analysis=l["analysis_only"],range=[l["start_step"],l["end_step"]],status=l["status"],source_steps=l["original_steps"],full_proposal_action_indices=match_full,
            delivered_proposal_action_indices=match_exposed,source_first_presented=source["steps"][(l["start_step"] or 1)-1]["original_text"],
            source_last_presented=source["steps"][(l["end_step"] or len(rr))-1]["original_text"],ABC=pat,B_next_action=nextact(b),C_next_action=nextact(z)))
    n=len(ro);boot=Bootstrap([views()[r["t"]]["visible_sha256"] for r in ro])
    arms={k:dict(n=n,wins=sum(r[k] for r in rows),rate=mean(r[k] for r in rows)) for k in ("A","B","C")}
    pairs={}
    for refarm in ("A","B"):
        x=[r["C"] for r in rows];y=[r[refarm] for r in rows];p=boot.pair(x,y)
        pairs["C-"+refarm]=dict(**p,both_win=sum(a==b==1 for a,b in zip(x,y)),both_fail=sum(a==b==0 for a,b in zip(x,y)),net=sum(x)-sum(y))
    partial=[r for r in rows if r["status"]=="partial"]
    def dist(x):
        v=list(x);return dict(mean=mean(v),median=median(v),min=min(v),max=max(v)) if v else None
    metrics=dict(batch=batch,n=n,arms=arms,paired=pairs,patterns={f"{i:03b}":sorted(groups[f"{i:03b}"]) for i in range(8)},
        old_ceiling=old,new_wins_beyond_all_previously_tested_histories=sorted(r["t"] for r in rows if r["ABC"]=="001" and r["old_history_coverage"]=="all_tested_histories_failed"),
        extraction_status=dict(Counter(l["status"] for l in ls.values())),source_frequency=dict(source_count),strict_partial=len(partial),unchanged_bytes=sum(l["byte_identical_to_full"] for l in ls.values()),
        lengths={k:dist(r[k] for r in rows) for k in ("source_steps","delivered_steps","full_tokens","delivered_tokens")},
        relevance=dict(proposed=len([r for r in rows if r["has_proposal_action"]]),partial=len(partial),full_contains_exact_proposal=sum(r["proposal_action_in_source"] for r in partial),
            span_contains_exact_proposal=sum(r["proposal_action_in_presented"] for r in partial),changed_fourth_dispatch=sum(r["fourth_dispatched_changed"] for r in partial),changed_fourth_replies=sum(r["fourth_model_messages_changed"] for r in partial)),
        gate_threshold_each=5,advance=(batch=="pilot" and all(p["net"]>=5 for p in pairs.values())))
    new=total(e["new_cost"] for e in episodes.values());ext=total(response_cost(r) for r in ex.values());prop=total(q["proposal_cost"] for q in qs.values())
    ev=jl(out/"environment_events.jsonl");cpath=total(e["path_cost"] for e in episodes.values())
    sums=dict(batch=batch,new_full_environment_attempts=0,new_C_continuations=sum(e["mode"]=="new_local" for e in episodes.values()),reused_B_for_C=sum(e["mode"]=="reused_B" for e in episodes.values()),
        reused_A=n,reused_B=n,real_resets=sum(s["kind"]=="reset" for s in ev),prefix_replay_actions=sum(s["kind"]=="replay_action" for s in ev),
        new_suffix_actions=sum(e["new_env_steps"] for e in episodes.values()),extraction=ext,new_C_actor=new,new_research_total=total([ext,new]),
        archived_proposal_equivalent=prop,proposal_new_research_calls=0,deployment_A=total(a_cost),deployment_B=total(b_cost),deployment_actor_path=cpath,deployment_C_including_proposal_and_extract=total([cpath,prop,ext]),
        unreceipted_extraction_attempts=sum(e["fault"]=="interrupted_unreceipted" for e in ex.values()),
        extraction_response_seconds=sum((x["receipt"]["seconds"] or 0) for x in ex.values()),archived_proposal_response_seconds=sum(q["proposal_seconds"] for q in qs.values()),
        new_C_actor_response_seconds=actor_seconds,new_C_branch_seconds_including_reset_replay_and_actor=sum(e["seconds"] for e in episodes.values()),
        distinct_tokenizer_length_measurements=len({h for r in ls.values() for h in (r["selected_content_sha256"],r["source_sha256"])}),
        token_accounting="Tokenizer length probes are separate from generation. Reused A/B and proposed decisions make no new inference in the study. Single-path deployment includes the full C actor path plus the static proposal and extraction.")
    if write:
        csvout(out/"task_comparison.csv",rows);dumpjl(out/"local_experience_feedback.jsonl",fb);dumpjl(out/"decision_relevance_evidence.jsonl",detail)
        put(out/"metrics_summary.json",metrics);put(out/"cost_summary.json",sums)
    return rows,fb,detail,metrics,sums
if __name__=="__main__":
    m=analyze(sys.argv[1] if len(sys.argv)>1 else "pilot")[3]
    print(m["batch"],{a:v["wins"] for a,v in m["arms"].items()},"expand",m["advance"])
