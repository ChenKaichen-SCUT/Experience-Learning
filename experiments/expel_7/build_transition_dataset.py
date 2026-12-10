"""Custodian only. Reads archived receipts, normalizes repeated use, and writes facts and proof links."""
from collections import Counter,defaultdict
from common7 import *
from engineering.temporal import facts,feedback_label
def canoncmd(s):return " ".join(s.casefold().split())
def lockey(p,n=None):return p+("#"+str(n) if n else "")
def refs():
    sources={};mx=csvrows(E[2]/"transfer_matrix.csv");idx=lines(E[2]/"intervention_episodes.jsonl");byid={r["execution_id"]:r for r in idx}
    def add(p,n,t,h,alias,reset=None,game=None,first=None,steps=None):
        k=lockey(p,n);v=sources.setdefault(k,dict(path=p,line=n,t=t,episode_hash=None,reset=None,game=None,first=None,steps=None,aliases=[]));assert v["t"]==t
        for a,b in (("episode_hash",h),("reset",reset),("game",game),("first",first),("steps",steps)):
            if b is not None:assert v[a] in (None,b),(k,a);v[a]=b
        v["aliases"].append(alias)
    for r in idx:add(r["path"],r["line"],r["target_task_id"],r["episode_sha256"],"E2/use/"+r["execution_id"],r["reset_sha256"],r["target_game_id"],r["request_sha256"],r["env_steps"])
    for i,r in enumerate(mx,2):
        for q in ("baseline","intervention"):
            z=byid[r[q+"_id"]];assert z["target_task_id"]==r["target_task_id"]
            if q=="intervention":assert z["episode_sha256"]==r["episode_sha256"]
            sources[lockey(z["path"],z["line"])]["aliases"].append(f"E2/matrix/{i}/{q}")
    for r in lines(E[2]/"experience_target_catalog.jsonl"):
        for arm,z in r["arms"].items():add(z["path"],z["line"],r["target_task_id"],None,"E2/catalog/"+arm,r["reset_sha256"],r["target_game_id"],z["initial_request_sha256"],z["env_steps"])
    for r in lines(E[4]/"state_feedback.jsonl"):
        for side in ("control","intervention"):
            z=r[side+"_episode_ref"];p=z["path"] if "path" in z else rel(E[4]/z["file"])
            add(p,z.get("line"),r["t"],z["episode_sha256"],"E4/learning/"+r["id"]+"/"+side,game=r["game_id"])
    for r in lines(E[4]/"dynamic_evaluation_episodes.jsonl"):
        for arm in r["arms"]:add(rel(E[4]/r["file"]),None,r["t"],r["episode_sha256"],"E4/formal/"+arm,steps=r["env_steps"])
    for r in get(E[5]/"pilot_manifest.json")["selected"]:
        for arm in "AB":
            z=r[arm];add(rel(E[4]/z["file"]),None,r["t"],z["episode_sha256"],"E5/"+arm)
    for r in lines(E[5]/"local_evaluation_episodes.jsonl"):
        p=r["file"] if r["mode"]=="reused_B" else rel(E[5]/r["file"]);add(p,None,r["t"],r["episode_sha256"],"E5/C")
    for r in lines(E[6]/"evaluation_episodes.jsonl"):
        p=r["file"] if r["arm"]=="A" else rel(E[6]/r["file"]);add(p,None,r["t"],r["episode_sha256"],"E6/"+r["arm"])
    for c in lines(E[6]/"decision_contrast_catalog.jsonl"):
        for o in c["origins"]:
            for side in ("success","failure"):
                z=o[side+"_episode_ref"];add(z["path"],z.get("line"),c["source_target"],z["episode_sha256"],"E6/contrast/"+c["contrast_id"]+"/"+o["id"]+"/"+side)
    return sources
def collect():
    sources=refs();byfile=defaultdict(list)
    for k,r in sources.items():byfile[r["path"]].append((k,r))
    rows={};episodes={};aliases=0;logical_steps=raw_steps=0;unverified=[];paths=set();ginfo={};holders=defaultdict(set)
    for fn,items in sorted(byfile.items()):
        p=ROOT/fn;islines=items[0][1]["line"] is not None;data=lines(p) if islines else objgz(p)
        for key,r in items:
            d=data[r["line"]-1] if islines else data;ep=d.get("episode",d);eh=tag(ep);t=r["t"];g=ep["game_id"];init=ep["initial"];rh=tag(init)
            tr=ep["trajectory"];K=len(tr);assert init["game_id"]==g and r["episode_hash"] in (None,eh) and r["reset"] in (None,rh) and r["game"] in (None,g) and r["steps"] in (None,K)
            assert isinstance(ep["success"],bool) and (tr[-1]["environment"] if tr else init)["won"]==ep["success"]
            # Some E0 references keep the original task identifier. The true game/reset and HTTP hashes arbitrate.
            if r["first"] is not None:assert tag((ep["model_calls"] or ep.get("refused_requests"))[0]["request"])==r["first"]
            ids=sorted(set(r["aliases"]));aliases+=len(ids);logical_steps+=K*len(ids);raw_steps+=K
            src=dict(locator=key,aliases=ids);old=episodes.get(eh)
            if old:assert old["t"]==t and old["game_id"]==g;old["sources"].append(src);continue
            xs=list(facts(ep));assert len(xs)==K
            from engineering.temporal import opening
            task,initial=opening(init);gi=dict(t=t,cohort=t[0],reset_sha256=rh,initial_text_sha256=th(initial),task_and_opening_sha256=th(initial+"\n\n"+task))
            assert ginfo.setdefault(g,gi)==gi
            prev=tag([g,rh]);rt=[]
            for s,f in zip(tr,xs,strict=True):
                n=s["step"];b=f["before"];a=f["action"];aft=f["after"];receipt=tag(s["environment"])
                bs=tag([g,rh,b]);ik=tag([bs,a]);tk=tag([ik,aft,receipt]);y=feedback_label(aft)
                if tk not in rows:rows[tk]=dict(transition_id=tk,input_id=ik,state_id=bs,game_id=g,t=t,cohort=t[0],decision_step=n,before=b,action=a,after=aft,y_no_effect=y,terminal=dict(outcomes=[]),inference=None,provenance=dict(reset_sha256=rh,receipt_sha256=receipt,episode_prefix=[]))
                row=rows[tk];row["provenance"]["episode_prefix"].append([eh,prev]);row["terminal"]["outcomes"].append(ep["success"]);rt.append(tk)
                holders[ik].add(tk);prev=tag([prev,a["dispatched_command"],aft["visible_observation"],receipt])
            pathid=tag([g,rh,rt,ep["success"]]);paths.add(pathid)
            episodes[eh]=dict(episode_hash=eh,game_id=g,t=t,success=ep["success"],steps=K,receipt_path_sha256=pathid,termination=ep["termination_reason"],sources=[src],transitions=rt)
    ordered=sorted(rows.values(),key=lambda r:(r["t"],r["decision_step"],r["transition_id"]))
    for r in ordered:
        x=sorted(set(r["terminal"]["outcomes"]));r["terminal"]=dict(episode_success=x[0] if len(x)==1 else None,outcomes=x);r["provenance"]["episode_prefix"].sort();r["source_episode_ids"]=[e for e,_ in r["provenance"]["episode_prefix"]]
    for e in episodes.values():e["sources"].sort(key=lambda z:z["locator"])
    groups=defaultdict(set);counts=Counter();conf=Counter();feedback=Counter()
    for r in ordered:
        groups[canoncmd(r["action"]["dispatched_command"])].add(r["state_id"]);counts[r["cohort"]]+=1;feedback[r["after"]["raw_environment_observation"]]+=1
    for k,ts in holders.items():
        if len(ts)>1:
            xx=[rows[i] for i in ts];conf["different_receipt"]+=1;conf["different_visible"]+=len({x["after"]["visible_observation"] for x in xx})>1;conf["different_raw"]+=len({x["after"]["raw_environment_observation"] for x in xx})>1;conf["different_binary_label"]+=len({x["y_no_effect"] for x in xx})>1
    summary=dict(source_locator_count=len(sources),source_alias_refs=aliases,steps_at_locator_level=raw_steps,steps_if_all_aliases_expanded=logical_steps,unique_episode_hashes=len(episodes),steps_after_episode_dedup=sum(e["steps"] for e in episodes.values()),unique_observed_episode_paths=len(paths),transitions=len(ordered),games=len(ginfo),by_cohort=dict(counts),games_by_cohort=dict(Counter(v["cohort"] for v in ginfo.values())),terminal_memberships=dict(Counter(str(r["terminal"]["outcomes"]) for r in ordered)),episodes_by_success=dict(Counter(str(e["success"]) for e in episodes.values())),unique_candidate_texts=len(groups),actions_in_multiple_states=sum(len(s)>1 for s in groups.values()),state_action_entries_for_repeated_texts=sum(len(s) for s in groups.values() if len(s)>1),unique_inputs=len(holders),conflicts=dict(conf),no_effect=sum(r["y_no_effect"] for r in ordered),raw_feedback_types=len(feedback),raw_feedback_counts=dict(feedback),unverified=unverified)
    return ordered,[episodes[k] for k in sorted(episodes)],ginfo,summary
def main():
    tic=time.perf_counter();rs,es,gi,s=collect();gzrows(OUT/"transition_dataset.jsonl.gz",rs);gzrows(OUT/"source_episode_index.jsonl.gz",es);put(OUT/"game_identities.json",gi);put(OUT/"transition_dataset_summary.json",s);put(WORK/"dataset_time.json",time.perf_counter()-tic)
    print({k:v for k,v in s.items() if k not in ("raw_feedback_counts","unverified")},flush=True)
if __name__=="__main__":main()
