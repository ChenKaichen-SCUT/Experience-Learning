"""Freeze new games using resets and identity checks only; no actor or task outcome is consulted."""
from collections import Counter
import subprocess

from shared4 import ONE,OUT,ROOT,WORK,ZERO,fh,fix,get,put,sha,tag
from world4 import worker


def manifest():
    from expel_paths import DATA,game_task
    from data import identity,static_matches
    import upstream as off
    from games1 import IDENTITIES,semantic_room
    image=subprocess.check_output(["docker","image","inspect","--format","{{.Id}}","local/alf0-text:aaba687"],text=True).strip()
    assert image==get(ROOT/"protocol/alf1/environment.lock.json")["image_id"]
    older=get(ZERO/"test_manifest.json")
    witness={z["game_id"]:z["visible_text"] for z in get(ONE/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    seen=get(ONE/"independent_manifest.json")
    previous=[dict(r,official_task=witness[r["game_id"]]) for r in older["prior_identities"]]+older["games"]+seen["games"]+seen["exclusions"]
    assert len(previous)==85+134+140
    chosen,excluded,resets,inventory=[],[],{},{}
    for split in ("valid_unseen","valid_seen","valid_train","train"):
        base=DATA/split
        order=sorted([p.relative_to(base).as_posix() for p in base.rglob("game.tw-pddl")],key=lambda s:tag([42,split,s]))
        inventory[split]=dict(files=len(order),ordered_paths_sha256=tag(order),screened=0)
        if split in ("valid_seen","valid_unseen"):
            known={r["path"] for r in previous}
            assert set(order)<=known
            inventory[split]["already_screened"]=len(order)
            continue
        if len(chosen)>=128: continue
        with worker(split,"manifest-"+split) as w:
            for path in order:
                if len(chosen)>=128: break
                inventory[split]["screened"]+=1
                p=base/path
                if "movable" in path or "Sliced" in path or not get(p)["solvable"]:
                    excluded.append(dict(split=split,path=path,reasons=["outside_native_eligibility"]))
                    continue
                g=dict(path=path,split=split,task_type=off.utils.get_env_name_from_gamefile(path),**identity(split,path))
                loc=WORK/"cohort_resets"/(g["game_id"]+".json")
                if not loc.exists(): put(loc,w.reset(g))
                reset=get(loc)
                assert g["game_id"]==reset["game_id"] and not reset["won"]
                text=game_task(reset)
                refs=[]
                for old in previous+chosen:
                    reasons=[k for k in IDENTITIES if g[k]==old[k]]
                    if old["official_task"]==text: reasons.append("same_visible_text")
                    if semantic_room(g,text)==semantic_room(old,old["official_task"]): reasons.append("same_visible_room_and_semantic_goal")
                    if reasons: refs.append([old["game_id"],reasons])
                st=static_matches(text,get(p.with_name("traj_data.json")),g["task_type"])
                g.update(official_task=text,visible_sha256=sha(text.encode()))
                if refs or st:
                    excluded.append(dict(**g,prior_matches=refs,static_matches=st))
                    continue
                t=f"N{len(chosen)+1:03d}"
                chosen.append(dict(**g,task_id=t,reset_sha256=tag(reset)))
                resets[t]=reset
    fix(OUT/"independent_test_manifest.json",dict(games=chosen,exclusions=excluded,catalog=inventory,prior_identities=len(previous),
        prior_witness_sha256=tag(previous),selection="fixed seed 42 path hash; no outcomes",image=image,actual_split_counts=dict(Counter(g["split"] for g in chosen))))
    fix(OUT/"independent_resets.json",resets)
    print("Frozen independent sample",len(chosen),inventory,flush=True)


if __name__=="__main__": manifest()
