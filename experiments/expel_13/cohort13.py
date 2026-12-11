"""Identity custodian. Full historical registries and real reset receipts stay outside the actor."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from common13 import *
from engineering.temporal import opening

IDENTITY = ("path","game_id","game_sha256","metadata_sha256","initial_sha256","initial_goal_fingerprint")

def prior():
    original=get(E[0]/"test_manifest.json")
    independent=get(E[1]/"independent_manifest.json")
    novel=get(E[4]/"independent_test_manifest.json")
    x=get(E[11]/"new_game_manifest.json")
    visible={v["game_id"]:v["visible_text"] for v in get(E[1]/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    old=[dict(r,official_task=visible[r["game_id"]]) for r in original["prior_identities"]]
    old+=original["games"]+original["excluded"]+independent["games"]+independent["exclusions"]+novel["games"]+novel["exclusions"]+x["games"]
    collected={k:{r[k] for r in old if k in r} for k in IDENTITY}
    rooms={r["official_task"].rpartition("\n\n")[0] for r in old if r.get("official_task")}
    exact={r["official_task"] for r in old if r.get("official_task")}
    semantic={semantic_key(r["path"],r["official_task"]) for r in old if r.get("official_task")}
    for i in range(4):
        sample=get(ROOT/f"protocol/alf{i}/sample_manifest.json")["games"]
        assert all(g["game_sha256"] in collected["game_sha256"] for g in sample.values())
    assert set(get(E[7]/"game_identities.json"))<=collected["game_id"]
    assert {s["game_id"] for s in get(E[12]/"diagnostic_state_manifest.json")["states"]}<={g["game_id"] for g in x["games"]}
    return collected,rooms,exact,semantic

def semantic_key(path,task):
    return (task.splitlines()[0],path.split("/")[0].rsplit("-",1)[0].lower())

def eligible_order(candidates, families):
    families=sorted(families,key=lambda fam:(tag([42,fam]),fam))
    quota={fam:5+int(i<2) for i,fam in enumerate(families)}
    remaining=list(candidates)
    picked=[]
    family_count=Counter()
    room_count=Counter()
    used={k:set() for k in IDENTITY}
    texts=set()
    sem=set()
    def take(family,cap):
        options=[g for g in remaining if g["task_type"]==family and room_count[g["opening_sha256"]]<cap and
                 not any(g[k] in used[k] for k in IDENTITY) and g["official_task"] not in texts and
                 semantic_key(g["path"],g["official_task"]) not in sem]
        if not options:return False
        g=min(options,key=lambda r:(room_count[r["opening_sha256"]],r["split"]!="valid_train",tag([42,r["game_id"]]),r["path"]))
        picked.append(g)
        remaining.remove(g)
        for k in IDENTITY:used[k].add(g[k])
        texts.add(g["official_task"])
        sem.add(semantic_key(g["path"],g["official_task"]))
        family_count[family]+=1
        room_count[g["opening_sha256"]]+=1
        return True
    for cap in (2,32):
        while len(picked)<32:
            changed=[take(f,cap) for f in families if family_count[f]<quota[f]]
            if not any(changed):break
    while len(picked)<32:
        ordered=sorted(families,key=lambda f:(family_count[f],families.index(f)))
        if not any(take(f,32) for f in ordered):break
    return [dict(g,task_id=f"Y{i:03d}") for i,g in enumerate(picked,1)],quota

def prepare():
    runtime()
    from expel_paths import DATA,game_task
    from data import identity,static_matches
    from world4 import worker
    import upstream as off
    tic=time.perf_counter()
    image=subprocess.check_output(["docker","image","inspect","--format","{{.Id}}","local/alf0-text:aaba687"],text=True).strip()
    assert image==get(ROOT/"protocol/alf1/environment.lock.json")["image_id"]
    previous,rooms,exact,sem=prior()
    static_rooms={ex.splitlines()[0] for group in off.alf.FEWSHOTS.values() for ex in group}
    families=sorted(off.alf.PREFIXES)
    archive={r["game_id"]:r for r in stream(E[10]/"discovery_resets.jsonl.gz")}
    earlier=get(E[10]/"new_game_manifest.json")
    events={r["game_id"]:r["sha256"] for r in earlier["discovery_events"]}
    origins={(r["split"],r["path"]):r["game_id"] for r in earlier["screened"]}
    assert len(archive)==1441 and set(events)==set(archive)
    for gid,r in archive.items():assert tag(r["reset"])==r["sha256"]==events[gid] and gid==r["reset"]["game_id"]
    rows=[]; resets={}; pending=defaultdict(list)
    for split in ("valid_train","train"):
        root=DATA/split
        for file in sorted(root.rglob("game.tw-pddl")):
            path=file.relative_to(root).as_posix()
            gid=th(path)
            row=dict(split=split,path=path,game_id=gid)
            rows.append(row)
            if path in previous["path"] or gid in previous["game_id"]:
                row["status"]="registered_identity"
                continue
            if "movable" in path or "Sliced" in path or not get(file)["solvable"]:
                row["status"]="outside_native_eligibility"
                continue
            g=dict(**identity(split,path),path=path,split=split,task_type=off.utils.get_env_name_from_gamefile(path))
            assert g["task_type"] in families
            row.update(g)
            overlap=[k for k in IDENTITY if g[k] in previous[k]]
            if overlap:
                row.update(status="registered_identity",matched_fields=overlap)
                continue
            if gid in archive and origins.get((split,path))==gid:
                resets[(split,gid)]=archive[gid]["reset"]
                row["reset_origin"]="E10_screen_only"
            else:
                pending[split].append(g)
                row["reset_origin"]="E13_screen_only"
    print("Inventory complete; original reset calls by split", {k:len(v) for k,v in pending.items()},flush=True)
    def lane(split,index,group):
        # Separate seeded native workers. Assignment does not influence ranking or sampling.
        result={}
        with worker(split,f"expel13-screen-{split}-{index}") as w:
            for g in group:
                gid=g["game_id"]
                receipt=WORK/"screen"/split/(gid+".json")
                if not receipt.exists():
                    reply=w.reset(g)
                    assert reply["game_id"]==gid and not(reply["won"] or reply["done"])
                    put(receipt,dict(game_sha256=g["game_sha256"],reply=reply))
                entry=get(receipt)
                assert entry["game_sha256"]==g["game_sha256"] and entry["reply"]["game_id"]==gid
                result[(split,gid)]=entry["reply"]
        return result
    for split,group in pending.items():
        if not group:continue
        worker(split,"expel13-prime-"+split)  # write the identical mount adapter before threads
        lanes=min(4,len(group))
        with ThreadPoolExecutor(lanes) as pool:
            jobs=[pool.submit(lane,split,i,group[i::lanes]) for i in range(lanes)]
            for job in jobs:resets.update(job.result())
    candidates=[]
    for row in rows:
        if "status" in row:continue
        split,gid=row["split"],row["game_id"];r=resets[split,gid]
        task=game_task(r);room=opening(r)[1]
        assert gid==r["game_id"] and not(r["won"] or r["done"])
        row.update(reset_sha256=tag(r),opening_sha256=th(room),official_task=task)
        reasons=[]
        if room in rooms:reasons.append("registered_opening")
        if room in static_rooms:reasons.append("original_example_opening")
        if task in exact:reasons.append("registered_full_visible_text")
        if semantic_key(row["path"],task) in sem:reasons.append("registered_semantic_room_goal")
        if static_matches(task,get((DATA/split/row["path"]).with_name("traj_data.json")),row["task_type"]):reasons.append("original_example_task")
        row["reasons"]=reasons
        row["status"]="excluded_after_reset" if reasons else "eligible"
        if not reasons:
            candidates.append({k:v for k,v in row.items() if k not in ("status","reasons","reset_origin")})
    selected,quota=eligible_order(candidates,families)
    registry=dict(count=len(selected),games=selected,quota=quota,eligible_count=len(candidates),seed=42,
                  design_sha256=fh(HERE/"design.json"))
    locked(OUT/"new_game_manifest.json",registry)
    gzrows(OUT/"screened_inventory.jsonl.gz",rows)
    gzrows(OUT/"new_screen_receipts.jsonl.gz",(dict(split=split,game_id=gid,sha256=tag(r),reset=r) for (split,gid),r in sorted(resets.items()) if any(g["game_id"]==gid for g in pending[split])))
    zipped(OUT/"new_resets.json.gz",{g["task_id"]:resets[g["split"],g["game_id"]] for g in selected})
    audit=dict(source_files=files([E[0]/"test_manifest.json",E[1]/"independent_manifest.json",E[1]/"cohort_audit_inputs.json",E[4]/"independent_test_manifest.json",
             E[7]/"game_identities.json",E[10]/"new_game_manifest.json",E[10]/"discovery_resets.jsonl.gz",E[11]/"new_game_manifest.json",E[12]/"diagnostic_state_manifest.json",
             *[ROOT/f"protocol/alf{i}/sample_manifest.json" for i in range(4)]]),
             inventory_counts=dict(Counter(r["split"] for r in rows)),historical_field_counts={k:len(s) for k,s in previous.items()},
             historical_field_hashes={k:tag(sorted(s)) for k,s in previous.items()},historical_openings=sorted(map(th,rooms)),static_openings=sorted(map(th,static_rooms)),
             status=dict(Counter(r["status"] for r in rows)),reset_counts=dict(Counter(r["reset_origin"] for r in rows if "reset_origin" in r)),
             available_by_family=dict(Counter(g["task_type"] for g in candidates)),available_by_split=dict(Counter(g["split"] for g in candidates)),
             available_openings=len({g["opening_sha256"] for g in candidates}),selected_by_family={k:sum(g["task_type"]==k for g in selected) for k in quota},
             selected_by_split=dict(Counter(g["split"] for g in selected)),selected_openings=dict(Counter(g["opening_sha256"] for g in selected)),
             requested=32,selected=len(selected),screen_Qwen=0,screen_actions=0,native_environment_image=image,
             files=files(OUT/n for n in ("screened_inventory.jsonl.gz","new_screen_receipts.jsonl.gz","new_game_manifest.json","new_resets.json.gz")))
    locked(OUT/"identity_audit.json",audit)
    if not (OUT/"screen_time.json").exists():put(OUT/"screen_time.json",dict(seconds=time.perf_counter()-tic))
    print("Registered",len(selected),audit["selected_by_family"],"openings",len(audit["selected_openings"]),flush=True)

if __name__=="__main__":prepare()
