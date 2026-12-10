"""Identity custodian. Only this component reads game metadata for duplicate checks."""
from collections import Counter
from common10 import *
from engineering.temporal import opening
def prepare():
    runtime()
    from expel_paths import DATA,game_task
    from games1 import IDENTITIES,semantic_room
    from data import identity,static_matches
    from world4 import worker
    import upstream as off
    e0=get(E[0]/"test_manifest.json");e1=get(E[1]/"independent_manifest.json");e4=get(E[4]/"independent_test_manifest.json")
    texts={r["game_id"]:r["visible_text"] for r in get(E[1]/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    old=[dict(r,official_task=texts[r["game_id"]]) for r in e0["prior_identities"]]+e0["games"]+e0["excluded"]+e1["games"]+e1["exclusions"]+e4["games"]+e4["exclusions"]
    previous={k:{r[k] for r in old if k in r} for k in IDENTITIES}
    rooms={r["official_task"].rpartition("\n\n")[0] for r in old if r.get("official_task")}
    semantic={semantic_room(r,r["official_task"]) for r in old if r.get("official_task")}; full={r["official_task"] for r in old if r.get("official_task")}
    prior=dict(rows=len(old),openings=len(rooms),identities={k:len(v) for k,v in previous.items()},identity_set_hashes={k:tag(sorted(v)) for k,v in previous.items()},opening_set_sha256=tag(sorted(rooms)),sources=[rel(E[0]/"test_manifest.json"),rel(E[1]/"cohort_audit_inputs.json"),rel(E[1]/"independent_manifest.json"),rel(E[4]/"independent_test_manifest.json")])
    games=[];screened=[];inventory={};known_new=set();stored={}
    for split in ("valid_train","train"):
        base=DATA/split;paths=sorted([p.relative_to(base).as_posix() for p in base.rglob("game.tw-pddl")],key=lambda p:tag([42,th(p)]))
        inventory[split]=dict(count=len(paths),order_sha256=tag(paths))
        if len(games)==32:continue
        with worker(split,"expel10-identities") as w:
            for path in paths:
                if len(games)==32:break
                gid=th(path);row=dict(split=split,path=path,game_id=gid);screened.append(row)
                if path in previous["path"] or gid in previous["game_id"]:
                    row["status"]="prior_identity";continue
                p=base/path
                if "movable" in path or "Sliced" in path or not get(p)["solvable"]:
                    row["status"]="outside_native_eligibility";continue
                g=dict(path=path,split=split,task_type=off.utils.get_env_name_from_gamefile(path),**identity(split,path))
                matches=[k for k in IDENTITIES if g[k] in previous[k] or (k,g[k]) in known_new]
                if matches:row.update(status="duplicate_identity",fields=matches);continue
                cache=WORK/"cohort_resets"/(gid+".json")
                if not cache.exists():
                    reply=w.reset(g);put(cache,reply);append(WORK/"new_screen_events.jsonl",dict(kind="discovery_reset",game_id=gid,sha256=tag(reply)))
                reply=get(cache);assert reply["game_id"]==gid and not reply["won"]
                task=game_task(reply);room=opening(reply)[1]
                reasons=[]
                if room in rooms:reasons.append("identical_visible_opening")
                if semantic_room(g,task) in semantic:reasons.append("semantic_room_goal")
                if task in full:reasons.append("identical_full_visible_text")
                st=static_matches(task,get(p.with_name("traj_data.json")),g["task_type"])
                if st:reasons.append("original_static_example")
                if reasons:row.update(status="excluded_after_reset",reasons=reasons,reset_sha256=tag(reply));continue
                t=f"X{len(games)+1:03d}";row.update(status="selected",t=t)
                games.append(dict(**g,task_id=t,reset_sha256=tag(reply),opening_sha256=th(room),official_task=task))
                stored[t]=reply
                for k in IDENTITIES:known_new.add((k,g[k]))
                # A shared opening between two unseen tests is documented. It is not a
                # duplicate training observation, and distinct semantic goals remain eligible.
                full.add(task);semantic.add(semantic_room(g,task))
    locked(OUT/"new_game_manifest.json",dict(games=games,count=len(games),counts_by_source=dict(Counter(r["split"] for r in games)),prior_exposure=prior,inventory=inventory,screened=screened,config_sha256=fh(HERE/"design.json"),screening_policy="identity/reset only; no candidate actions or Qwen; exclude every historical room match; disclose shared rooms within new games",new_opening_multiplicities=dict(Counter(g["opening_sha256"] for g in games)),discovery_events=lines(WORK/"new_screen_events.jsonl")))
    zipped(OUT/"new_resets.json.gz",stored)
    print("Registered new games",len(games),Counter(r["split"] for r in games),flush=True)
if __name__=="__main__":prepare()

