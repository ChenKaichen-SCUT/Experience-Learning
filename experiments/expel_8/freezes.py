"""Content-addressed stage boundaries; the scientific datasets and scores exclude wall-clock receipts."""
from common8 import *

CODE=("design.json","common8.py","build_value_dataset.py","prepare_value_splits.py","task_value_predictor.py",
      "joint_effect_value_predictor.py","evaluate_value_ranking.py","analyze_results.py","freezes.py")

def freeze_training():
    cp=get(OUT/"checkpoint_manifest.json"); assert cp["commit"]==BASE and cp["preregistration_sha256"]==fh(HERE/"design.json")
    sp=get(OUT/"value_split_manifest.json")
    put(OUT/"training_freeze.json",dict(stage="before fitting any ExpeL-8 head",code=digest_files(HERE,CODE),
        training_packets={s:sp["plans"][s]["train_packet_sha256"] for s in SPLITS},dataset=sp["value_dataset_sha256"],
        split_sha256=fh(OUT/"value_split_manifest.json"),checkpoint_sha256=fh(OUT/"checkpoint_manifest.json")))

def freeze_models():
    t=get(OUT/"training_freeze.json");validate(HERE,t["code"])
    tables={}
    for s in SPLITS:
        folder=OUT/"models"/s; f=get(folder/"fit.json")
        assert f["training_packet"]==t["training_packets"][s] and f["parameter_sha256"]==fh(folder/"parameters.npz")
        tables[s]=digest_files(folder,("parameters.npz","fit.json","support.json","read_audit.json"))
    put(OUT/"value_model_manifest.json",dict(stage="before held-out prediction",training_freeze=fh(OUT/"training_freeze.json"),
        head_order=list(HEADS),archived_M2=get(OUT/"checkpoint_manifest.json")["all_nine_model_hashes"],
        models=tables,total_new_parameters=sum(get(OUT/"models"/s/"fit.json")["new_parameters"] for s in SPLITS)))

def freeze_predictions():
    m=get(OUT/"value_model_manifest.json"); bundles={}
    for s in SPLITS:
        folder=OUT/"predictions"/s; validate(OUT/"models"/s,m["models"][s])
        bundles[s]=digest_files(folder,("value.jsonl.gz","joint.jsonl.gz","geometry.jsonl.gz","read_audit.json","cost.json"))
    files={}
    for leaf,name in (("value","value_predictions.jsonl.gz"),("joint","joint_predictions.jsonl.gz")):
        gzrows(OUT/name,(r for s in SPLITS for r in lines(OUT/"predictions"/s/(leaf+".jsonl.gz")))); files[name]=fh(OUT/name)
    put(OUT/"prediction_freeze.json",dict(stage="before outcome-scoring program",models=fh(OUT/"value_model_manifest.json"),
        splits=bundles,forecasts=files))
