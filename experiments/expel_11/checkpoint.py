"""Verify sealed identities, real content and old exclusion evidence without a reset."""
from collections import Counter
from common11 import *
def checkpoint(check_local=True):
    mf=E[10]/"new_game_manifest.json";rp=E[10]/"new_resets.json.gz"
    assert fh(mf)==GAME_SHA and fh(rp)==RESET_SHA and fh(MP)==RISK_SHA
    m=get(mf);games=m["games"];resets=unz(rp)
    ids={g["game_id"] for g in games};assert len(games)==len(ids)==32 and len(resets)==32
    prev=get(E[10]/"formal_summary.json");gate=get(E[10]/"formal_evaluation_freeze.json")
    assert prev["status"]=="not_run" and prev["paths"]==0 and gate["eligible"] is False and not lines(E[10]/"agent_execution_episodes.jsonl")
    old=get(E[0]/"test_manifest.json");v=get(E[1]/"independent_manifest.json");n=get(E[4]/"independent_test_manifest.json")
    prior=old["prior_identities"]+old["games"]+old["excluded"]+v["games"]+v["exclusions"]+n["games"]+n["exclusions"]
    keys=("path","game_id","game_sha256","initial_sha256","metadata_sha256","initial_goal_fingerprint")
    banned={k:{r[k] for r in prior if k in r} for k in keys}
    oldrooms={r["official_task"].rpartition("\n\n")[0] for r in prior if r.get("official_task")}|{r["visible_text"].rpartition("\n\n")[0] for r in get(E[1]/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    for g in games:
        assert all(g[k] not in banned[k] for k in keys)
        for k in keys:banned[k].add(g[k])
        r=resets[g["task_id"]];assert r["game_id"]==g["game_id"]==th(g["path"]) and tag(r)==g["reset_sha256"] and not(r["won"] or r["done"])
        txt=r["observation"].removeprefix("-= Welcome to TextWorld, ALFRED! =-\n\n").strip();room=txt.rpartition("\n\n")[0]
        assert txt==g["official_task"] and th(room)==g["opening_sha256"] and room not in oldrooms
        if check_local:
            f=ROOT/".local/alf0/data/json_2.1.1"/g["split"]/g["path"]
            assert [fh(p) for p in (f,f.with_name("initial_state.pddl"),f.with_name("traj_data.json"))]==[g[k] for k in ("game_sha256","initial_sha256","metadata_sha256")]
    rooms=Counter(g["opening_sha256"] for g in games);splits=Counter(g["split"] for g in games);assert len(rooms)==8 and splits=={"train":31,"valid_train":1}
    assert all(git("rev-parse",t+"^{}")==h for t,h in MILE.items())
    tr=get(E[7]/"trained_predictor_manifest.json");f=get(E[7]/"feature_freeze.json");q=tr["models"]["UV_N"]["M2"];assert tr["feature_freeze"]==fh(E[7]/"feature_freeze.json")
    assert q["parameters"]==RISK_SHA and q["feature_config"]==fh(E[7]/"feature_config.json") and q["input_vectors"]==fh(E[7]/"embeddings/inputs/manifest.json") and q["train_packet"]==fh(E[7]/"training/UV_N.jsonl.gz")
    assert all(fh(E[7].parent/k)==h for k,h in f["code"].items())
    src=[mf,rp,MP,E[10]/"formal_summary.json",E[10]/"formal_evaluation_freeze.json",E[10]/"agent_execution_episodes.jsonl",E[7]/"feature_freeze.json",E[7]/"trained_predictor_manifest.json",E[7]/"feature_config.json",E[7]/"training/UV_N.jsonl.gz",E[7]/"embeddings/inputs/manifest.json",E[1]/"final_rules_p1.json",E[4]/"model_runtime.json",E[6]/"native_adapter_witness.json",E[0]/"environment_info.json"]
    assert len(get(E[1]/"final_rules_p1.json")["rules"])==17
    assert all(sha(blob_at(BASE,p))==fh(p) for p in src)
    return dict(base=BASE,tags=MILE,files={rel(p):fh(p) for p in src},feature_code=f["code"],games=32,sources=dict(splits),openings=dict(rooms),prior_rows=len(prior),prior_formal_paths=prev["paths"],new_screening_resets=0,original_manifest_unchanged=True,local_content_attestation="All 32 game, initial-state and metadata files checked at registration.")
if __name__=="__main__":
    locked(OUT/"checkpoint_manifest.json",checkpoint());raw(OUT/"new_game_manifest.json",(E[10]/"new_game_manifest.json").read_bytes());print("Verified 32 registered games and frozen M2 without environment calls.")
