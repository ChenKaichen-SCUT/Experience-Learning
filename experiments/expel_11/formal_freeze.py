from common11 import *
def create():
    assert get(OUT/"intervention_protocol_tests.json")["formal_games_used"]==0 and get(OUT/"predictor_regression.json")["conditions"]==3795
    paths=[HERE/f for f in ("common11.py","checkpoint.py","design.json","risk_predictor.py","risk_intervention.py","actor_adapter.py","alternative.py","evaluate_agent.py","protocol_tests.py","regression.py","formal_freeze.py")]
    paths += [OUT/f for f in ("checkpoint_manifest.json","predictor_regression.json","intervention_protocol_tests.json","new_game_manifest.json")]
    paths += [ROOT/n for n in get(OUT/"checkpoint_manifest.json")["files"]]
    paths += [E[10].parent/k for k in ("candidate_generator.py","execution_journal.py","continuation_policy.py")]+[E[4].parent/k for k in ("state_context_encoder.py","branch4.py","world4.py")]+[E[6].parent/"native_adapter.py",E[0].parent/"evaluate.py",E[0].parent/"model.py",E[0].parent/"upstream.py",E[7].parent/"engineering/temporal.py"]
    d=dict(base=BASE,files={rel(p):fh(p) for p in paths},runtime_hash=fh(E[4]/"model_runtime.json"),
        original_ExpeL10_eligible=False,independent_ExpeL11_registered=True,groups=["A","B"],registered_games=32,maximum_paths=64,design=get(HERE/"design.json"),
        new_screening_resets=0,candidate_fallback="retain untouched native history",future_labels_visible_to_selector=False)
    locked(OUT/"formal_evaluation_freeze.json",d)
if __name__=="__main__":create()
