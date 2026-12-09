"""Portable cohort-screening witnesses for verification, never imported by either selector."""
from collections import defaultdict
from pathlib import Path
import re
from shared4 import ROOT,ONE,OUT,TWO,WORK,ZERO,fh,get,gz,jl,put,sha,tag,ungz

def previous():
    witness={r["game_id"]:r["visible_text"] for r in get(ONE/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    a=get(ZERO/"test_manifest.json");b=get(ONE/"independent_manifest.json")
    return [dict(r,official_task=witness[r["game_id"]]) for r in a["prior_identities"]]+a["games"]+b["games"]+b["exclusions"]

def create():
    base=ROOT/".local/alf0/data/json_2.1.1"
    m=get(OUT/"independent_test_manifest.json")
    paths={k:sorted([p.relative_to(base/k).as_posix() for p in (base/k).rglob("game.tw-pddl")],key=lambda s:tag([42,k,s])) for k in m["catalog"]}
    facts={}
    rows=m["games"]+m["exclusions"]
    for r in rows:
        p=base/r["split"]/r["path"]; ini=p.with_name("initial_state.pddl"); meta=p.with_name("traj_data.json")
        if "initial_sha256" not in r: continue
        raw=re.sub(r";[^\n]*","",ini.read_text(encoding="utf8").lower()).split("(:init",1)[1].split("(:goal",1)[0]
        atoms=sorted(" ".join(a.split()) for a in re.findall(r"\(([^()]+)\)",raw))
        params=get(meta)["pddl_params"]
        facts[r["game_id"]]=dict(atoms=atoms,metadata_targets=[v.lower() for v in [params["object_target"],params["parent_target"] or params["toggle_target"]] if v],
            game_sha256=fh(p),metadata_sha256=fh(meta),initial_sha256=fh(ini))
    gz(OUT/"independent_cohort_witness.json.gz",dict(ordered_paths=paths,identity_witness=facts))
    put(OUT/"environment_audit.json",dict(image=get(ROOT/"protocol/alf1/environment.lock.json")["image_id"],
        worker_sha256={s:fh(WORK/(s+"_worker.py")) for s in sorted({r["split"] for r in m["games"]})},
        learning_runtime_digest=fh(TWO/"model_runtime.json"),base_worker=fh(ZERO.parent/"world_worker.py"),adaptation="change only the configured evaluation data directory for the archived valid_train games; same TextWorld, decoding and stopping."))
    verify()

def verify():
    m=get(OUT/"independent_test_manifest.json");audit=ungz(OUT/"independent_cohort_witness.json.gz")
    refs=previous(); assert tag(refs)==m["prior_witness_sha256"]
    assert len(refs)==m["prior_identities"]
    seen=[]
    allby={(r["split"],r["path"]):r for r in m["games"]+m["exclusions"]}; ids={r["task_id"] for r in m["games"]}
    static={d["shortest_id"]:d["task"].splitlines()[:2] for d in get(ZERO/"retrieval_catalog.json")["docs"] if d["shortest_id"].startswith("static/")}
    def semantic(r):return (r["official_task"].splitlines()[0],r["path"].split("/")[0].rsplit("-",1)[0].lower())
    for sp in ("valid_unseen","valid_seen","valid_train","train"):
        raw=audit["ordered_paths"][sp];info=m["catalog"][sp]
        assert len(raw)==info["files"] and tag(raw)==info["ordered_paths_sha256"] and sorted(raw,key=lambda s:tag([42,sp,s]))==raw
        if sp in ("valid_unseen","valid_seen"):
            assert set(raw)<={r["path"] for r in refs}
        for path in raw[:info["screened"]]:
            r=allby[sp,path]
            if "initial_sha256" not in r: continue
            f=audit["identity_witness"][r["game_id"]]
            assert r["game_id"]==sha(path.encode()) and tag([semantic(r)[1],f["atoms"]])==r["initial_goal_fingerprint"] and r["visible_sha256"]==sha(r["official_task"].encode())
            assert all(r[k]==f[k] for k in ("initial_sha256","game_sha256","metadata_sha256"))
            hits=[]
            for prev in refs+seen:
                reasons=[k for k in ("path","game_id","game_sha256","initial_sha256","metadata_sha256","initial_goal_fingerprint") if r[k]==prev[k]]
                if prev["official_task"]==r["official_task"]:reasons.append("same_visible_text")
                if semantic(r)==semantic(prev): reasons.append("same_visible_room_and_semantic_goal")
                if reasons:hits.append([prev["game_id"],reasons])
            matches=[h for h,(room,goal) in static.items() if h.split("/")[1]==r["task_type"] and room==semantic(r)[0] and all(re.search(r"\b"+re.escape(s)+r"\b",goal.lower()) for s in f["metadata_targets"])]
            assert hits==r.get("prior_matches",[]) and sorted(matches)==sorted(r.get("static_matches",[]))
            assert (r.get("task_id") in ids)==(not hits and not matches)
            if not hits and not matches:seen.append(r)
    assert seen==m["games"] and len(seen)==128
    resets=get(OUT/"independent_resets.json")
    assert all(tag(resets[g["task_id"]])==g["reset_sha256"] and resets[g["task_id"]]["observation"].endswith(g["official_task"]) for g in seen)

if __name__=="__main__":create()
