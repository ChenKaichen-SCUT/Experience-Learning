"""Construct evidence from U/V only. No test manifest or N-game data is opened here."""
from collections import Counter,defaultdict
from common6 import *
def visstep(s):
    return dict(step=s["step"],action=s["dispatched"],visible_observation=s["actor_feedback"],environment_observation=s["environment"]["observation"])
def sourcepair(a,b,description):
    if a["game_id"]!=b["game_id"] or a["initial"]!=b["initial"]:return None,"different_initial_state"
    assert a["task_id"]==b["task_id"] and a["success"]!=b["success"]
    goal=description.split("\n\n")[-1];opening=description[:-(len(goal)+2)]
    assert a["initial"]["observation"].endswith(description)
    hist=[];hashes=[];win,lose=(a,b) if a["success"] else (b,a)
    for i,(left,right) in enumerate(zip(win["trajectory"],lose["trajectory"]),1):
        assert i==left["step"]==right["step"]
        if left["dispatched"]!=right["dispatched"]:
            def side(ep):
                d=[visstep(s) for s in ep["trajectory"][i-1:]]
                return dict(first_different_action=d[0]["action"],immediate_visible_feedback=d[0]["visible_observation"],
                    immediate_environment_observation=d[0]["environment_observation"],subsequent_actions_and_feedback=d[1:],
                    terminal_outcome=bool(ep["success"]),terminal_reason=ep["termination_reason"],
                    environment_receipt_hashes=[tag(s["environment"]) for s in ep["trajectory"][i-1:]])
            obj=dict(source_game_id=a["game_id"],source_target=a["task_id"],task_description=goal,initial_visible_observation=opening,
                shared_execution_history=hist,decision_step=i,decision_visible_state=hist[-1]["visible_observation"] if hist else opening,
                branch_success=side(win),branch_failure=side(lose),prefix_verification=dict(initial_sha256=tag(a["initial"]),shared_full_receipt_hashes=hashes))
            return obj,None
        if left["environment"]!=right["environment"]:return None,"different_receipt_after_same_dispatch"
        if left["actor_feedback"]!=right["actor_feedback"]:return None,"different_actor_observation_after_same_dispatch"
        hist.append(visstep(left));hashes.append(tag(left["environment"]))
    return None,"no_two_distinct_dispatched_actions_before_termination"
def make():
    vs=get(THREE/"visible_tasks.json");fs=jl(THREE/"experience_feedback.jsonl");ss=jl(E4/"state_feedback.jsonl");proof={x["target"]:x for x in jl(E4/"prefix_verification.jsonl")}
    mx=csvrows(TWO/"transfer_matrix.csv");ix={q["execution_id"]:q for q in jl(TWO/"intervention_episodes.jsonl")}
    assert {v["target"][0] for v in fs}=={v["t"][0] for v in ss}=={"U","V"}
    store={};issues=[];rawcounts=Counter();cache={};last=None
    def use(kind,t,a,b,A,B,origin):
        assert a["task_id"]==b["task_id"]==t and a["game_id"]==b["game_id"]==vs[t]["game_id"]
        assert tag(a)==A["episode_sha256"] and tag(b)==B["episode_sha256"]
        rawcounts[kind]+=1
        origin.update(stage=kind,success_episode_ref=A if a["success"] else B,failure_episode_ref=B if a["success"] else A,
            initial_actor_requests_equal=a["model_calls"][0]["request"]==b["model_calls"][0]["request"])
        obj,why=sourcepair(a,b,vs[t]["description"])
        if why:
            issues.append(dict(t=t,reason=why,origin=origin));return
        key="CT-"+tag(obj)[:24]
        if key not in store:store[key]=dict(contrast_id=key,**obj,origins=[])
        store[key]["origins"].append(origin)
    for f in ss:
        if not f["state_delta"]:continue
        t=f["t"];a=raw_ref(f["control_episode_ref"],cache);e=f["intervention_episode_ref"];assert e["file"]=="state_episodes/"+t+".json.gz"
        b=ungz(E4/e["file"]);P=dict(proof[t]);del P["target"]
        assert P["ok"] and tag(P)==f["prefix_verification_sha256"] and P["prefix_sha256"]==f["state_sha256"]
        assert a["trajectory"][:3]==b["trajectory"][:3] and b["model_calls"][:b["prefix_calls"]]==a["model_calls"][:b["prefix_calls"]]
        B=dict(path=(E4/e["file"]).relative_to(ROOT).as_posix(),episode_sha256=e["episode_sha256"])
        use("E4",t,a,b,f["control_episode_ref"],B,dict(id=f["id"],pair_label=f["label"],verified_step3=P["prefix_sha256"]))
    for f in fs:
        if not f["delta"]:continue
        t=f["target"]
        if t!=last:cache={k:v for k,v in cache.items() if k.suffix!=".gz"};last=t
        for k in ("baseline","intervention"):
            z=f[k];assert ix[z["execution_id"]]["episode_sha256"]==z["episode_sha256"]
        for n in f["matrix_csv_lines"]:
            z=mx[n-2];assert z["target_task_id"]==t and int(z["transfer_delta"])==f["delta"]
        A,B=f["baseline"],f["intervention"]
        use("E2",t,raw_ref(A,cache),raw_ref(B,cache),A,B,dict(id=f["feedback_id"],matrix_lines=f["matrix_csv_lines"],pair_label=f["outcome_pair"]))
    rows=sorted(store.values(),key=lambda x:x["contrast_id"]);e4=[x for x in rows if any(o["stage"]=="E4" for o in x["origins"])]
    chosen={v["contrast_id"] for v in e4};covered={x["source_game_id"] for x in e4};by=defaultdict(list)
    for r in rows:
        if r["contrast_id"] not in chosen and any(o["stage"]=="E2" for o in r["origins"]):by[r["source_game_id"]].append(r["contrast_id"])
    games=sorted(by,key=lambda g:(g in covered,tag([42,g]),g))[:48]
    ids=[x["contrast_id"] for x in e4]+[min(by[g],key=lambda k:(tag([42,g,k]),k)) for g in games]
    m=dict(allowed_cohorts=["U","V"],source_feedback={"E2":len(fs),"E4":len(ss)},discordant=dict(rawcounts),valid_origins=dict(Counter(o["stage"] for r in rows for o in r["origins"])),
        distinct_contrasts=len(rows),unique_games=len({r["source_game_id"] for r in rows}),invalid=issues,selected=ids,
        selected_E4=len(e4),extra_E2_games=len(games),extra_previously_uncovered=sum(g not in covered for g in games),selected_games=len(covered|set(games)),
        evidence_unit="both full environment receipts plus both visible and actual action-observation sequences and terminal outcomes; episode origins preserved")
    return rows,m
def main():
    r,m=make();locked_lines(OUT/"decision_contrast_catalog.jsonl",r);locked(OUT/"learning_manifest.json",m);print("Contrasts",len(r),"selected",len(m["selected"]),"invalid",len(m["invalid"]),flush=True)
if __name__=="__main__":main()
