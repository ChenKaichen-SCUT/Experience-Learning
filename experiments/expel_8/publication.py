"""Release inventory and actual scientific-stage Git history."""
import platform
import subprocess
from common8 import *

STAGES=[("preregistration","50532dafff615352fa6be1da26353c8803660dbf"),
        ("data_and_code_before_fit","899abeccd9f2bbd0a7999772f22f84506f502895"),
        ("models_before_prediction","90847dc6d71eacc6f68ded0232bafba7556bda9f"),
        ("predictions_before_scoring","27b5f276aa79bc0cc802f3c9db4d3ac4e257be6e"),
        ("outcome_evaluation_before_interpretation","d59f49872ea0f03b84439240cee981acee6bb9a5")]

def history():
    out=[]
    for name,h in STAGES:
        files=subprocess.check_output(["git","diff-tree","--no-commit-id","--name-only","-r",h,"--","experiments/expel_8"],cwd=ROOT).decode().splitlines()
        out.append(dict(stage=name,commit=h,files=files))
    put(OUT/"publication_stages.json",out)

def cost():
    import numpy,scipy,threadpoolctl
    data=get(OUT/"costs/data_build.json")["seconds"];sp=get(OUT/"costs/split.json")["seconds"]
    fits={s:get(OUT/"models"/s/"fit.json") for s in SPLITS}
    preds={s:get(OUT/"predictions"/s/"cost.json") for s in SPLITS}
    put(OUT/"cost_summary.json",dict(data_reconstruction_seconds=data,split_preparation_seconds=sp,
        total_data_seconds=data+sp,train_total_seconds=sum(f["total_seconds"] for f in fits.values()),
        optimizer_only_seconds=sum(z["optimization_seconds"] for f in fits.values() for z in f["heads"].values()),
        candidate_forecast_total_seconds=sum(f["seconds"] for f in preds.values()),
        by_direction={s:dict(train_seconds=fits[s]["total_seconds"],predict_seconds=preds[s]["seconds"],
             head_optimization_seconds={h:fits[s]["heads"][h]["optimization_seconds"] for h in HEADS}) for s in SPLITS},
        new_parameters_per_head=513,new_parameters_all_splits=4617,new_parameters_float64_bytes=4617*8,
        trained_heads=9,new_Qwen_generations=0,new_environment_executions=0,new_MPNet_encodings=0,
        prior_E7_training_runs=0,online_games=0,token_budget_added=False,python=platform.python_version(),
        numpy=numpy.__version__,scipy=scipy.__version__,threadpoolctl=threadpoolctl.__version__,threads=4,device="CPU",
        scope="Elapsed computation inside the recorded scientific workers; pool setup, verification replays, documentation, Git and network outside these timings. Reproduction checks are not new training data or experiments."))

def inventory():
    files=[p.relative_to(HERE).as_posix() for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and
           p.name!="release_manifest.json" and not p.name.endswith(".tmp")]
    put(OUT/"release_manifest.json",dict(files=digest_files(HERE,files),entries=len(files),
        scope="All ExpeL-8 release files except this manifest. Prior experiment trees are unchanged and verified separately."))

if __name__=="__main__":{"stages":history,"cost":cost,"inventory":inventory}[sys.argv[1]]()
