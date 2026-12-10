from common10 import *
def main():
    manifests=[E[7]/x for x in ("trained_predictor_manifest.json","feature_freeze.json","predictions/UV_N/manifest.json")]
    manifests += [E[9]/x for x in ("checkpoint_manifest.json","relative_progress_model_manifest.json","state_distance_model_manifest.json","algorithm_freeze.json","candidate_progress_comparison.csv","progress_candidate_pairs.jsonl.gz","progress_graph.jsonl.gz","progress_split_manifest.json","action_progress_predictions.jsonl.gz")]
    manifests += [E[8]/x for x in ("value_dataset.jsonl.gz","candidate_value_comparison.csv")]
    assert all(git("rev-parse",t+"^{}")==v for t,v in MILE.items())
    assert [fh(p) for p in MODELS]==[get(manifests[0])["models"]["UV_N"]["M2"]["parameters"],get(E[9]/"relative_progress_model_manifest.json")["models"]["UV_N"]["parameters"],get(E[9]/"state_distance_model_manifest.json")["models"]["UV_N"]["parameters"]]
    trees={f"expel_{i}":git("rev-parse",BASE+f":experiments/expel_{i}") for i in (7,8,9)}
    locked(OUT/"checkpoint_manifest.json",dict(base=BASE,tags=MILE,git_trees_including_reports_data_code_models=trees,sha256={rel(p):fh(p) for p in manifests+MODELS}))
if __name__=="__main__":main()

