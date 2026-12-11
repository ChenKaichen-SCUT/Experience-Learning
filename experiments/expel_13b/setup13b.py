"""Pre-execution checks and the immutable list of every file consumed by the decision policy."""
from common13b import *
from verify_cohort13b import verify as verify_cohort

def regression():
    import regression13
    from generate_experience_candidate import messages, PROMPT
    from reselect13b import static_material
    runtime()
    import upstream
    local_examples=static_material()[1].__globals__["official"].alf.FEWSHOTS
    assert all([v.splitlines()[:2] for v in local_examples[f]]==[v.splitlines()[:2] for v in xs] for f,xs in upstream.alf.FEWSHOTS.items())
    pred,ret,integrated=regression13.regress()
    integrated["native"]=regression13.engineering()
    for name,value in (("predictor_regression",pred),("retrieval_regression",ret),("integration_protocol_tests",integrated)):
        assert value==get(OLD/(name+".json"))
        locked(OUT/(name+".json"),value)
    packet_rows=lines(E[12]/"generation_inputs.jsonl.gz")
    refs={r["t"]:r["sources"] for r in stream(E[12]/"retrieved_evidence.jsonl.gz")}
    for r in packet_rows:
        packet=r["packet"]
        a,b=[messages(packet,ev) for ev in ([],[s["evidence"] for s in refs[r["t"]]])]
        assert a[0]==b[0] and a[1]["role"]==b[1]["role"] and all(v[1]["content"].startswith(PROMPT+"\n") for v in (a,b))
        data=[json.loads(v[1]["content"][len(PROMPT)+1:]) for v in (a,b)]
        assert data[0].pop("historical_decision_evidence")==[] and len(data[1].pop("historical_decision_evidence"))==3 and data[0]==data[1]
    cv=verify_cohort()
    assert cv["selected"]==32 and cv["selected_learning_game_identity_overlaps"]==0
    locked(OUT/"adapter_regression.json",dict(shared_request_packets=len(packet_rows),retained_native_tests=integrated["native"],formal_test_games_used_for_debug=0,
          selected_games=32,original_protocol_eligible=0,retained_exclusion_checks=True,original_parser_and_dispatch=True,static_example_fields_exact=True))
    print("Verified parent and native regression, with 32 independent admissions",flush=True)

def freeze():
    import native_reference
    assert len(games())==32 and verify_cohort()["selected"]==32
    native_reference.OUT=OUT
    native_reference.create()
    old=get(OLD/"historical_joint_replay.json")
    assert old["accepted"]==get(OUT/"integration_protocol_tests.json")["accepted"]
    archived=lines(E[12]/"controlled_execution_episodes.jsonl")
    for arm,source in (("B","G0"),("C","G1")):
        assert sorted(r["t"] for r in archived if r["arm"]==source and r["t"] in old["accepted"][arm] and r["success"])==old["wins_on_selected_archived_branches"][arm]
    locked(OUT/"historical_joint_replay.json",old)
    old_cfg=get(OLD/"formal_evaluation_freeze.json")
    check_files(old_cfg["files"])
    paths=[ROOT/p for p in old_cfg["files"]]
    paths += [STUDY/n for n in ("common13b.py","reselect13b.py","verify_cohort13b.py","checkpoint13b.py","setup13b.py","run.py","design.json","PROTOCOL.zh.md","resolved_config.yaml","protocol_change.json")]
    paths += [OUT/n for n in ("checkpoint_manifest.json","new_game_manifest.json","new_resets.json.gz","identity_audit.json","revised_screening_inventory.jsonl.gz","revised_coverage_diagnostics.json","predictor_regression.json","retrieval_regression.json","integration_protocol_tests.json","historical_joint_replay.json","adapter_regression.json","native_replay_reference.json")]
    paths += [ROOT/k for k in get(OUT/"checkpoint_manifest.json")["files"]]
    paths += [E[11].parent/"native_reference.py",E[0].parent/"data.py",E[12]/"retrieval_index.jsonl.gz"]
    locked(OUT/"formal_evaluation_freeze.json",dict(base=PARENT_REVISION,arms=list(ARMS),design=design(),games=32,registered_paths=96,
             runtime_hash=fh(E[11]/"model_runtime.json"),parent_core_sha256=fh(PARENT/"online_joint.py"),files=files(paths)))
    print("Frozen 96 independent paths",flush=True)
