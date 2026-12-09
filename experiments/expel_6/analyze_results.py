"""Outcome reader, separate from the two live kernels. All contrasts use paired games."""
from collections import Counter,defaultdict
from common6 import *
def eref(p):return p.relative_to(ROOT).as_posix()
def load_A():
    plan=get(E4/"formal_execution_plan.json")["roster"];ix={(r["t"],r["condition"]):r for r in jl(E4/"dynamic_evaluation_episodes.jsonl")}
    out={}
    for g in get(OUT/"pilot_manifest.json")["selected"]:
        t=g["task_id"];r=ix[t,plan[t]["aliases"]["B1"]];p=E4/r["file"];d=ungz(p);a=d.get("episode",d)
        assert tag(a)==r["episode_sha256"] and a["game_id"]==g["game_id"] and tag(a["initial"])==g["reset_sha256"] and a["used_rules"]
        out[t]=(a,dict(file=eref(p),episode_sha256=tag(a)))
    return out
def normalized(r):
    text=r["call"]["request"]["messages"][0]["content"];pre=prompt("review_prompt.txt")+"\n\n";assert text.startswith(pre)
    data=json.loads(text[len(pre):]);data["historical_decision_evidence"]=[];return data
def first_view(z,s):
    d=z["decision"]
    return dict(step=z["step"],state=z["state"],retrieved_ids=z["retrieved_ids"],cited=d["cited_ids"],decision=d,changed=z["changed_action"],proposed_dispatched=z["proposed_dispatch_spelling"],
        final_action=d["final_action"],dispatched=s["dispatched"],immediate_visible_feedback=s["actor_feedback"],review_request_sha256=tag(z["call"]["request"]))
def divergence(b,c):
    hist=[];diff_info=None
    for i,(s,q) in enumerate(zip(b["trajectory"],c["trajectory"])):
        if s["dispatched"]!=q["dispatched"]:
            rb,rc=b["reviews"][i],c["reviews"][i]
            return dict(kind="different_dispatch",shared_steps=i,shared_execution=hist,common_raw_reset=b["initial"]==c["initial"],
                same_proposed_dispatch=rb["proposed_dispatch_spelling"]==rc["proposed_dispatch_spelling"],
                identical_review_input_excluding_evidence=normalized(rb)==normalized(rc),B=first_view(rb,s),C=first_view(rc,q))
        if s["environment"]!=q["environment"] or s["actor_feedback"]!=q["actor_feedback"]:
            return dict(kind="different_receipt_before_different_action",shared_steps=i,shared_execution=hist)
        hist.append(dict(action=s["dispatched"],feedback=s["actor_feedback"],receipt_sha256=tag(s["environment"])))
    return dict(kind="same_dispatched_trajectory" if len(b["trajectory"])==len(c["trajectory"]) else "one_ended_before_comparable_action",shared_steps=len(hist),shared_execution=hist)
def analyze(write=True):
    from statistics3 import Bootstrap
    roster=get(OUT/"pilot_manifest.json")["selected"];AA=load_A();bank={e["experience_id"]:e for e in jl(OUT/"decision_experience_bank.jsonl")}
    learning=jl(OUT/"decision_learning_trace.jsonl")
    rows=[];flat=[];episodes=[];difs=[];bags=defaultdict(list);cost_by={};proc={a:[] for a in ("B","C")}
    acts={};global_counts=Counter();retrieved=Counter();cited=Counter()
    for g in roster:
        t=g["task_id"];a,ar=AA[t];item=dict(t=t,game_id=g["game_id"],A=int(a["success"]),A_ending=a["termination_reason"],A_ref=ar["file"],A_sha256=ar["episode_sha256"])
        old=(a["model_calls"] or a.get("refused_requests"))[0]["request"]
        episodes.append(dict(t=t,arm="A",mode="archive",**ar,success=int(a["success"]),ending=a["termination_reason"],env_steps=a["env_steps"]))
        for arm in ("B","C"):
            p=OUT/"episodes"/arm/(t+".json.gz");z=ungz(p);acts[arm]=z;steps=z["trajectory"]
            assert z["initial"]==a["initial"] and (z["actor_calls"] or z["actor_refusals"])[0]["request"]==old
            assert z["game_id"]==g["game_id"] and z["t"]==t and z["arm"]==arm
            rs=z["reviews"];assert len(rs)==len(steps)
            item.update({arm:int(z["success"]),arm+"_ending":z["termination_reason"],arm+"_ref":p.relative_to(OUT).as_posix(),arm+"_sha256":tag(z),arm+"_steps":len(rs),
                arm+"_changed":sum(r["changed_action"] for r in rs),arm+"_cited":sum(bool(r["decision"]["cited_ids"]) for r in rs)})
            episodes.append(dict(t=t,arm=arm,mode="single_live_path",file=p.relative_to(OUT).as_posix(),episode_sha256=tag(z),success=int(z["success"]),ending=z["termination_reason"],env_steps=len(steps)))
            for r,s in zip(rs,steps,strict=True):
                ids=r["retrieved_ids"];d=r["decision"]
                flat.append(dict(t=t,arm=arm,step=r["step"],decision_state=r["state"],proposed_action=r["state"]["proposed_action"],retrieved_experience_ids=ids,
                    retrieved_evidence=[dict(experience_id=h,contrast_id=bank[h]["contrast_id"],contrast_sha256=bank[h]["contrast_sha256"],observed_facts=bank[h]["observed_facts"]) for h in ids],
                    nearest=r["retrieval"]["hits"] if r["retrieval"] else [],review_response=r["call"]["model_output"],review_request_sha256=tag(r["call"]["request"]),
                    reason_code=d["reason_code"],cited_experience_ids=d["cited_ids"],final_action=d["final_action"],changed_action=r["changed_action"],actual_dispatched=s["dispatched"],
                    actual_environment_feedback=s["actor_feedback"],raw_observation=s["environment"]["observation"],receipt_sha256=tag(s["environment"]),episode_file=p.relative_to(OUT).as_posix()))
                if arm=="C":
                    retrieved.update(ids);cited.update(set(d["cited_ids"]))
                    global_counts["cites_and_keeps"]+=bool(d["cited_ids"]) and not r["changed_action"]
                    global_counts["cites_and_changes"]+=bool(d["cited_ids"]) and r["changed_action"]
                    global_counts["changes_without_citation"]+=r["changed_action"] and not d["cited_ids"]
            mem=[r["retrieval"] for r in rs if r["retrieval"]]
            proc[arm].append(dict(ac=z["actor_cost"],rc=z["review_cost"],wall=z["seconds"],physical=Counter(e["kind"] for e in z["physical_events"]),steps=len(rs),
                environment_seconds=sum(s["environment_seconds"] for s in steps),
                as_sec=sum(i["seconds"] for i in z["actor_calls"])+sum(c["receipt"]["seconds"] for c in z["actor_refusals"]),
                rs_sec=sum((r["call"]["receipt"]["seconds"] or 0) for r in rs),review_faults=dict(Counter(r["decision"]["reason_code"] for r in rs)),
                unreceipted=sum(r["call"]["fault"]=="interrupted_unreceipted" for r in rs),native_fallbacks=sum(r["proposal_message_type"]=="thought" for r in rs),
                query_encoding=sum(r["vector"]["initial_encoding_seconds"] for r in mem if not r["encoding_cache_hit"]),rank_sec=sum(r["ranking_seconds"] for r in mem),
                retrieve_sec=sum(r["total_seconds"] for r in mem),cache_hits=sum(r["encoding_cache_hit"] for r in mem),chunked_queries=sum(len(r["vector"]["tokens"]["chunk_sizes"])>1 for r in mem)))
        b,c=acts["B"],acts["C"];d=divergence(b,c);pat="".join(str(item[k]) for k in ("A","B","C"));bags[pat].append(t)
        difs.append(dict(t=t,ABC=pat,**d));item.update(ABC=pat,B_minus_A=item["B"]-item["A"],C_minus_B=item["C"]-item["B"],C_minus_A=item["C"]-item["A"],
            first_action_comparison=d["kind"],shared_steps=d["shared_steps"],first_different_step=d["shared_steps"]+1 if d["kind"]=="different_dispatch" else None)
        for r in c["reviews"]:
            if r["changed_action"]:
                global_counts["changed_on_C_win" if c["success"] else "changed_on_C_loss"]+=1
                global_counts["changed_on_same_BC_outcome" if b["success"]==c["success"] else "changed_on_different_BC_outcome"]+=1
        rows.append(item)
    for arm,rs in proc.items():
        ac=total(r["ac"] for r in rs);rc=total(r["rc"] for r in rs);physical=sum((r["physical"] for r in rs),Counter());reasons=sum((Counter(r["review_faults"]) for r in rs),Counter())
        cost_by[arm]=dict(new_paths=len(rs),actor=ac,review=rc,total=total([ac,rc]),physical_events=dict(physical),review_decisions=dict(reasons),
            **{k:sum(r[k] for r in rs) for k in ("steps","wall","as_sec","rs_sec","environment_seconds","unreceipted","native_fallbacks","query_encoding","rank_sec","retrieve_sec","cache_hits","chunked_queries")})
    lcost=total(usage(x) for x in learning);idx=ungz(OUT/"decision_index.json.gz")
    costs6=dict(learning=lcost,learning_response_seconds=sum((r["receipt"]["seconds"] or 0) for r in learning),learning_environment_attempts=0,arms=cost_by,new_research_total=total([lcost,cost_by["B"]["total"],cost_by["C"]["total"]]),
        index_encoding_seconds=idx["seconds"],index_unique_texts=len(idx["vectors"]),index_segmented=sum(len(v["tokens"]["chunk_sizes"])>1 for v in idx["vectors"].values()),
        archived_A_paths=len(rows),new_A_calls=0,new_complete_paths=len(rows)*2,learning_unreceipted=sum(r["fault"]=="interrupted_unreceipted" for r in learning))
    boot=Bootstrap([r["game_id"] for r in rows]);pairs={}
    for a,b in (("B","A"),("C","B"),("C","A")):
        u=[r[a] for r in rows];v=[r[b] for r in rows];pairs[a+"-"+b]=dict(**boot.pair(u,v),both_win=sum(x==y==1 for x,y in zip(u,v)),both_fail=sum(x==y==0 for x,y in zip(u,v)),net=sum(u)-sum(v))
    diff=[d for d in difs if d["kind"]=="different_dispatch"]
    m=dict(n=len(rows),arms={k:dict(wins=sum(r[k] for r in rows),n=len(rows),rate=sum(r[k] for r in rows)/len(rows)) for k in ("A","B","C")},paired=pairs,
        patterns={f"{i:03b}":sorted(bags[f"{i:03b}"]) for i in range(8)},advance=pairs["C-A"]["net"]>=4 and pairs["C-B"]["net"]>=4 and len(bags["001"])>=2,
        learning_status=dict(Counter(e["status"] for e in bank.values())),review_usage=dict(global_counts),retrieved_counts=dict(retrieved),cited_counts=dict(cited),distinct_retrieved=len(retrieved),distinct_cited=len(cited),
        first_divergences=dict(kinds=dict(Counter(d["kind"] for d in difs)),same_proposed=sum(d["same_proposed_dispatch"] for d in diff),identical_non_evidence_inputs=sum(d["identical_review_input_excluding_evidence"] for d in diff),
          C_cited=sum(bool(d["C"]["cited"]) for d in diff),C_changed=sum(d["C"]["changed"] for d in diff)),
        games_with_C_changed=sum(r["C_changed"]>0 for r in rows),games_with_C_changed_and_same_BC=sum(r["C_changed"]>0 and r["B"]==r["C"] for r in rows))
    if write:
        csvout(OUT/"task_comparison.csv",rows);dumpjl(OUT/"decision_review_trace.jsonl",flat);dumpjl(OUT/"evaluation_episodes.jsonl",episodes);dumpjl(OUT/"first_divergences.jsonl",difs)
        put(OUT/"metrics_summary.json",m);put(OUT/"cost_summary.json",costs6)
    return rows,flat,episodes,difs,m,costs6
if __name__=="__main__":print(analyze()[4]["arms"],flush=True)
