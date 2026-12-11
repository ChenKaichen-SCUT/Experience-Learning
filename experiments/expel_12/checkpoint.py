from common12 import *
def check():
    assert git("merge-base","--is-ancestor",BASE,"HEAD")=="" and all(git("rev-parse",t+"^{commit}")==h for t,h in MILE.items())
    names={7:["transition_dataset.jsonl.gz","source_episode_index.jsonl.gz","game_identities.json","split_manifest.json","training/UV_N.jsonl.gz","trained_predictor_manifest.json","feature_config.json","features/U.jsonl.gz","features/V.jsonl.gz","embeddings/inputs/manifest.json","embeddings/inputs/texts.jsonl.gz"],
           11:["release_manifest.json","new_game_manifest.json","outcome_freeze.json","model_runtime.json","formal_evaluation_freeze.json","native_replay_reference.json","online_embeddings.jsonl.gz","task_comparison.csv","intervention_statistics.json","first_divergence_evidence.jsonl","decision_trace.jsonl.gz","execution_episodes.jsonl"],
           1:["final_rules_p1.json"],6:["native_adapter_witness.json"]}
    ps=[E[n]/x for n,xs in names.items() for x in xs]+[MODEL,ROOT/"AGENTS.md",E[7].parent/"state_action_encoder.py",E[7].parent/"effect_predictor.py",E[7].parent/"engineering/temporal.py",E[11].parent/"risk_predictor.py",E[11].parent/"actor_adapter.py",E[6].parent/"native_adapter.py",E[4].parent/"branch4.py",E[10].parent/"execution_journal.py",E[10].parent/"continuation_policy.py"]
    assert fh(MODEL)==PARAM_SHA
    for p in ps:
        k=rel(p)
        assert git("hash-object",str(p))==git("rev-parse",BASE+":"+k),k
        if p.is_relative_to(E[7].parent):assert git("rev-parse",BASE+":"+k)==git("rev-parse",MILE["expel-7-action-effect-v1"]+":"+k)
    split=get(E[7]/names[7][3])["plans"]["UV_N"]
    assert len(split["train_games"])==157 and split["train_transitions"]==10036 and len(get(E[1]/"final_rules_p1.json")["rules"])==17
    return dict(base=BASE,milestones=MILE,files=files(ps),risk_sha256=PARAM_SHA,learning_games=157,training_conditions=10036)
if __name__=="__main__":locked(OUT/"checkpoint_manifest.json",check())
