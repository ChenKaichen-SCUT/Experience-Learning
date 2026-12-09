"""Open final outcomes only after all formal actions and random refusal decisions were sealed."""
from collections import Counter,defaultdict
from statistics import mean
from shared4 import OUT,THREE,costs,csvout,fh,get,jl,put,tag,ungz
from measure4 import category,signal
from abstention_audit import fixed_rate

PAIRS=(("D4F","D3F"),("D4R","D3R"),("D4F","D1"),("D4R","D1"),("D4F","D5"),("D4R","D5"),
       ("D4R","D4F"),("D4R","Matched-R"),("D4R","B1"),("D4R","B2"),("D4F","B1"),("D4F","B2"),
       ("D2R","B1"),("D3R","B1"),("D4F","D2F"),("D3F","D2F"),("D-KernelF","I-KernelF"),
       ("D4F","D-KernelF"),("D3F","I-KernelF"),("D4R","D-KernelR"),("D3R","I-KernelR"),("B2","B1"),("B1","B0"))

def build():
    plan=get(OUT/"formal_execution_plan.json"); roster=plan["roster"]
    eps=jl(OUT/"dynamic_evaluation_episodes.jsonl");ix={(r["t"],r["condition"]):r for r in eps}
    states=get(OUT/"test_decision_states.json")["states"]; visible=get(OUT/"test_visible_catalog.json")
    preds={r["t"]:r for r in jl(OUT/"dynamic_selection_predictions.jsonl")}; tids=sorted(roster)
    rows=[]; path={};methodscores=defaultdict(list);choices={}
    def outcome(t,a):return ix[t,roster[t]["aliases"][a]]
    for t in tids:
        st=states[t];p=preds[t]; j=roster[t]; b=outcome(t,"B1")["success"]; c=outcome(t,"B2")["success"]
        assert set(j["aliases"])==set(get(OUT/"formal_freeze.json")["arms"])
        for a,(h,why) in j["actions"].items():
            e=outcome(t,a)
            used=bool(h) if a!="B2" else any(not h.startswith("static/") for h in visible[t]["full_ids"])
            r=dict(t=t,game_id=st["game_id"],arm=a,reached=int(st["reached"]),candidate_count=len(st["candidate_contents"]),
                supported_candidates=sum(z["support_count"]>0 for z in p["methods"]["D-Local5"]["scores"]),
                selected_content=h or "",selection_reason=why,used=int(used),eligible_refusal=int(why in ("nonpositive","unknown","matched_refuse") and bool(st["candidate_contents"]) and st["reached"]),
                success=e["success"],static_win=b,complete_expel_win=c,delta_static=e["success"]-b,delta_complete=e["success"]-c,ending=e["ending"],
                condition=e["condition"],receipt_file=e["file"],episode_sha256=e["episode_sha256"],env_steps=e["env_steps"],**e["path_cost"])
            rows.append(r);path[t,a]=r
        tested={e["condition"][2:]:e for e in eps if e["t"]==t and e["kind"]=="history_suffix"}
        for m,z in p["methods"].items():
            for s in z["scores"]:
                if s["h"] in tested:
                    methodscores[m].append((t,s,category(b,tested[s["h"]]["success"])))
        a,d=(p["methods"][z] for z in ("I-Local5","D-Local5"))
        sa,sd=({z["h"]:set(z["feedback_ids"]) for z in r["scores"]} for r in (a,d))
        changed=[k for k in sa if sa[k]!=sd[k]]
        choices[t]=dict(candidate_count=len(sa),neighbor_sets_changed=changed,forced_I=a["F"][0],forced_D=d["F"][0],
            actual_I=outcome(t,"D3F")["success"],actual_D=outcome(t,"D4F")["success"])
    return tids,rows,path,methodscores,choices,eps

def analyze():
    from statistics3 import Bootstrap
    tids,rows,path,scored,choices,eps=build()
    csvout(OUT/"task_comparison.csv",rows)
    st=get(OUT/"test_decision_states.json")["states"];mask=get(OUT/"matched_random_mask.json");v=get(OUT/"test_visible_catalog.json")
    arms=get(OUT/"formal_freeze.json")["arms"]
    totals={}
    for a in arms:
        rs=[path[t,a] for t in tids]; gains=sum(r["delta_static"]==1 for r in rs);loss=sum(r["delta_static"]==-1 for r in rs)
        totals[a]=dict(n=len(rs),wins=sum(r["success"] for r in rs),rate=mean(r["success"] for r in rs),
            gains=gains,losses=loss,net=gains-loss,used=sum(r["used"] for r in rs),used_rate=mean(r["used"] for r in rs),
            refusals=sum(r["eligible_refusal"] for r in rs),reasons=dict(Counter(r["selection_reason"] for r in rs)),endings=dict(Counter(r["ending"] for r in rs)),
            deployment_cost={k:sum(r[k] for r in rs) for k in ("requests","responses","input_tokens","output_tokens","refused_input_tokens","env_steps")})
    def compare(ts,pairs):
        if not ts:return {}
        boot=Bootstrap([st[t]["visible_key"] for t in ts])
        return {a+"-"+b:boot.pair([path[t,a]["success"] for t in ts],[path[t,b]["success"] for t in ts]) for a,b in pairs}
    supported=mask["supported_reached"]
    used=[t for t in tids if path[t,"D4R"]["used"]]
    common=[t for t in tids if path[t,"D3R"]["used"] and path[t,"D4R"]["used"]]
    gain=sum(path[t,"D4F"]["delta_static"]==1 for t in supported);loss=sum(path[t,"D4F"]["delta_static"]==-1 for t in supported)
    base_forced=sum(path[t,"D4F" if t in supported else "B1"]["success"] for t in tids)
    nref=len(supported)-len(used)
    rand=fixed_rate(gain,loss,len(supported)-gain-loss,nref,totals["D4R"]["wins"]-base_forced) if supported else {}
    rand.update(supported=len(supported),matched_actual_uses=totals["Matched-R"]["used"],learned_uses=len(used),applied_mask_sha256=fh(OUT/"matched_random_mask.json"),
        forced_supported_else_static_wins=base_forced,expected_matched_wins=base_forced+rand.get("random_withholding_expected_extra_wins",0),
        expected_matched_rate=(base_forced+rand.get("random_withholding_expected_extra_wins",0))/len(tids),fixed_seed_wins=totals["Matched-R"]["wins"],learned_wins=totals["D4R"]["wins"])
    assert len(used)==totals["Matched-R"]["used"]==mask["use_count"]
    put(OUT/"matched_random_abstention.json",rand)
    counters=Counter(e["kind"] for e in eps)
    prefixes=[ungz(OUT/"test_prefixes"/(t+".json.gz")) for t in tids]
    pe=jl(OUT/"formal-prefix_events.jsonl")+jl(OUT/"formal-run_events.jsonl")
    learn=get(OUT/"state_feedback_collection_cost.json")
    addcost={k:sum(r["new_cost"][k] for r in eps)+sum(p["new_cost"][k] for p in prefixes) for k in costs([])}
    empirical=dict(prefix_sessions=len(prefixes),prefix_actions=sum(r["env_steps"] for r in prefixes),unique_real_conditions=len(eps),condition_types=dict(counters),
        completed_independent_baseline_paths=len(prefixes)+counters["whole"],full_runs_without_split=counters["whole"]+counters["terminal_prefix"],
        static_continuations=counters["static_suffix"],historical_continuations=counters["history_suffix"],
        new_environment_actions_excluding_replay=sum(e["new_env_steps"] for e in eps)+sum(r["env_steps"] for r in prefixes),
        actual_resets=sum(e["kind"]=="reset" for e in pe),actual_replay_actions=sum(e["kind"]=="replay_action" for e in pe),formal_actor_cost=addcost,
        cost_by_deployed_policy={a:totals[a]["deployment_cost"] for a in arms})
    refused=[t for t in tids if path[t,"D4F"]["used"] and not path[t,"D4R"]["used"]]
    revised=[t for t,r in choices.items() if r["forced_I"]!=r["forced_D"]]
    res=dict(n=len(tids),arms=totals,paired=compare(tids,PAIRS),supported_pairing=compare(supported,PAIRS),d4_use_subset=compare(used,[("D4F","D3F"),("D4F","D1"),("D4F","D5")]),
        both_I_D_use_subset=compare(common,[("D4F","D3F")]),reached=sum(s["reached"] for s in st.values()),no_candidate=sum(not v[t]["candidates"] for t in tids),
        live_no_candidate=sum(st[t]["reached"] and not v[t]["candidates"] for t in tids),supported_live=len(supported),
        changes_I_to_D=dict(n=len(revised),gain=sum(choices[t]["actual_D"]>choices[t]["actual_I"] for t in revised),loss=sum(choices[t]["actual_D"]<choices[t]["actual_I"] for t in revised),ids=revised),
        changes_by_game=choices,refusal=dict(n=len(refused),harm_prevented=sum(path[t,"D4F"]["delta_static"]==-1 for t in refused),benefit_missed=sum(path[t,"D4F"]["delta_static"]==1 for t in refused)),
        observed_candidate_diagnostics={k:signal(c) for k,c in scored.items()},formal_cost=empirical,collection_cost=learn,
        timing=dict(learning_encoder=get(OUT/"learning_encoding.json")["seconds"],test_encoder=get(OUT/"test_encoding.json")["seconds"],formal_selection=get(OUT/"formal_selection_timing.json")["seconds"]),
        inference="Two-sided exact McNemar, 10000 game-paired percentile bootstrap and visible-text clustered sensitivity; no multiplicity adjustment. Candidate calibration restricted to real selected continuations.")
    put(OUT/"metrics_summary.json",res)
    print("Analyzed independent games",len(tids),"D4R wins",totals["D4R"]["wins"],flush=True)

if __name__=="__main__":analyze()
