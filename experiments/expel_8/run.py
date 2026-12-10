"""Offline command entry point. A replay writes to a fresh destination."""
import argparse
import shutil
import subprocess
import tempfile
from common8 import *

def call(script,*args,env=None):
    subprocess.run([sys.executable,"-E","-u",str(HERE/(script+".py")),*args],cwd=ROOT,env=env,check=True)

def replay(destination=None):
    folder=ROOT/".local/expel8";folder.mkdir(parents=True,exist_ok=True)
    dest=Path(destination).resolve() if destination else Path(tempfile.mkdtemp(prefix="replay-",dir=folder))
    if dest.exists() and any(dest.iterdir()):raise ValueError("Replay requires an empty output directory: "+str(dest))
    dest.mkdir(parents=True,exist_ok=True);shutil.copy2(HERE/"outputs/checkpoint_manifest.json",dest)
    env=dict(os.environ,EXPEL8_OUT=str(dest))
    for stage in ("data","split","freeze-training","train","freeze-models","predict","freeze-predictions","evaluate","seal-evaluation"):
        call("run",stage,env=env)
    reference=HERE/"outputs"; ev=get(reference/"evaluation_freeze.json")
    validate(dest,ev["outputs"])
    validate(dest,get(reference/"prediction_freeze.json")["forecasts"])
    print("Reproduced forecasts and scientific evaluation artifacts:",dest,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("data","split","freeze-training","train","freeze-models","predict",
        "freeze-predictions","evaluate","seal-evaluation","verify","replay","inspect"))
    p.add_argument("--split",choices=SPLITS);p.add_argument("--full",action="store_true");p.add_argument("--out")
    p.add_argument("--condition");a=p.parse_args()
    if a.stage=="replay": return replay(a.out)
    if a.out:raise ValueError("--out belongs to replay; set EXPEL8_OUT for individual stages")
    if a.stage=="inspect":
        import json
        if not a.condition: p.error("inspect requires --condition")
        row=next((r for r in lines(OUT/"value_dataset.jsonl.gz") if r["condition_id"]==a.condition),None)
        if row is None:p.error("unknown condition")
        print(json.dumps(row,ensure_ascii=False,indent=2));return
    if a.stage in ("train","predict"):
        for s in ((a.split,) if a.split else SPLITS):
            call("task_value_predictor" if a.stage=="train" else "joint_effect_value_predictor",s)
    elif a.stage.startswith("freeze-"):
        from freezes import freeze_training,freeze_models,freeze_predictions
        {"freeze-training":freeze_training,"freeze-models":freeze_models,"freeze-predictions":freeze_predictions}[a.stage]()
    elif a.stage=="verify":call("verify",*(["--full"] if a.full else []))
    else:call({"data":"build_value_dataset","split":"prepare_value_splits","evaluate":"evaluate_value_ranking",
               "seal-evaluation":"seal_evaluation"}[a.stage])
if __name__=="__main__":main()
