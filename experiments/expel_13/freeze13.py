from common13 import *

def main():
    import native_reference
    native_reference.OUT=OUT
    native_reference.create()
    integration=get(OUT/"integration_protocol_tests.json")
    assert integration["formal_games_used"]==0
    paths=[HERE/n for n in ("common13.py","online_joint.py","online_run13.py","cohort13.py","design.json","PROTOCOL.zh.md","resolved_config.yaml","regression13.py","freeze13.py")]
    paths += [OUT/n for n in ("checkpoint_manifest.json","new_game_manifest.json","new_resets.json.gz","identity_audit.json","predictor_regression.json","retrieval_regression.json","integration_protocol_tests.json","native_replay_reference.json")]
    paths += [E[11].parent/n for n in ("risk_predictor.py","risk_intervention.py","actor_adapter.py")]
    paths += [E[12].parent/n for n in ("risk12.py","retrieve_action_evidence.py","generate_experience_candidate.py")]
    paths += [E[4].parent/n for n in ("world4.py","branch4.py","state_context_encoder.py")]
    paths += [E[0].parent/n for n in ("upstream.py","evaluate.py","model.py","environment.py","world_worker.py")]
    paths += [E[7].parent/"state_action_encoder.py",E[7].parent/"effect_predictor.py",E[7].parent/"engineering/temporal.py",E[6].parent/"native_adapter.py",E[10].parent/"continuation_policy.py",E[10].parent/"execution_journal.py"]
    paths += [ROOT/k for k in get(OUT/"checkpoint_manifest.json")["files"]]
    for k in ("screened_inventory.jsonl.gz","new_screen_receipts.jsonl.gz"):paths.append(OUT/k)
    locked(OUT/"formal_evaluation_freeze.json",dict(base=BASE,arms=list(ARMS),design=get(HERE/"design.json"),games=len(games()),
           registered_paths=3*len(games()),runtime_hash=fh(E[11]/"model_runtime.json"),files=files(paths)))
    print("Frozen",len(games()),"games,",3*len(games()),"independent paths")

if __name__=="__main__":main()
