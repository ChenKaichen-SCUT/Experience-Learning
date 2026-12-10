"""Freeze data, code, model parameters and pre-outcome predictions in causal order."""
from common9 import *

CODE=("design.json","common9.py","build_progress_graph.py","build_progress_labels.py","audit_progress_labels.py",
      "state_texts.py","prepare_splits.py","learning9.py","state_distance_predictor.py","relative_progress_predictor.py",
      "evaluate_progress.py","metrics9.py","analyze_results.py","freezes.py")
DATA=("progress_graph.jsonl.gz","witness_paths.jsonl.gz","state_distance_labels.jsonl.gz","transition_progress_labels.jsonl.gz",
      "progress_candidate_pairs.jsonl.gz","progress_dataset_summary.json","progress_label_stability.json","witness_sensitivity.jsonl.gz")
EVAL=("metrics_summary.json","candidate_progress_comparison.csv","state_depth_comparisons.jsonl.gz","terminal_association.jsonl.gz","failure_evidence.json")
def algorithm():
    assert get(OUT/"progress_dataset_summary.json")["phase_C"]["training_permitted"]
    assert fh(HERE/"design.json")==get(OUT/"checkpoint_manifest.json")["design"]
    put(OUT/"algorithm_freeze.json",dict(stage="before D or P fit",code=hashes(HERE,CODE),labels=hashes(OUT,DATA),
        checkpoint=fh(OUT/"checkpoint_manifest.json"),splits=fh(OUT/"progress_split_manifest.json"),
        embedding=fh(OUT/"embedding/manifest.json"),features=hashes(OUT,["state_features/"+c+".jsonl.gz" for c in "UVN"])))
def models():
    f=get(OUT/"algorithm_freeze.json");check(HERE,f["code"])
    splits=get(OUT/"progress_split_manifest.json")["plans"]
    for kind,name in (("state","state_distance"),("progress","relative_progress")):
        ms={}
        for s in SPLITS:
            folder=OUT/"models"/s;q=get(folder/(kind+"_fit.json"));assert q["training_packet"]==splits[s]["training"][kind]
            assert q["parameters"]==fh(folder/(kind+".npz"))
            ms[s]=dict(parameters=q["parameters"],receipt=fh(folder/(kind+"_fit.json")),audit=fh(folder/(kind+"_audit.json")),
                training_packet=q["training_packet"],geometry_source="independent state-only map" if kind=="state" else q["source_M2"])
        put(OUT/(name+"_model_manifest.json"),dict(stage="before held-out prediction",algorithm=fh(OUT/"algorithm_freeze.json"),models=ms))
def predictions():
    h={};part={}
    for s in SPLITS:
        part[s]=hashes(OUT/"forecasts"/s,[k+ext for k in ("state","progress") for ext in (".jsonl.gz","_audit.json","_cost.json")])
    for k,filename in (("state","state_distance_predictions.jsonl.gz"),("progress","action_progress_predictions.jsonl.gz")):
        gzrows(OUT/filename,(r for s in SPLITS for r in lines(OUT/"forecasts"/s/(k+".jsonl.gz"))));h[filename]=fh(OUT/filename)
    put(OUT/"prediction_freeze.json",dict(stage="before reading test distance, terminal or pair labels for scoring",
        models=hashes(OUT,["state_distance_model_manifest.json","relative_progress_model_manifest.json"]),parts=part,predictions=h))
def evaluation():
    put(OUT/"evaluation_freeze.json",dict(prediction_freeze=fh(OUT/"prediction_freeze.json"),outputs=hashes(OUT,EVAL),
        pairs=fh(OUT/"progress_candidate_pairs.jsonl.gz"),state_labels=fh(OUT/"state_distance_labels.jsonl.gz")))
if __name__=="__main__":dict(algorithm=algorithm,models=models,predictions=predictions,evaluation=evaluation)[sys.argv[1]]()
