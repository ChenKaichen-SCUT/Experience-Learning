"""Release bookkeeping, measurements and immutable chronological Git boundary verification."""
import platform,subprocess
from common9 import *
def history():
    def g(*a):return subprocess.check_output(["git",*a],cwd=ROOT).decode().strip()
    steps=[("registration","design.json"),("phase_C_before_learning","outputs/progress_dataset_summary.json"),
           ("data_and_algorithms_before_fit","outputs/algorithm_freeze.json"),("models_before_prediction","outputs/state_distance_model_manifest.json"),
           ("predictions_before_evaluation","outputs/prediction_freeze.json"),("evaluated_results_before_reporting","outputs/evaluation_freeze.json")]
    prev=BASE;out=[]
    for name,file in steps:
        p="experiments/expel_9/"+file;h=g("log","-1","--diff-filter=A","--format=%H","--",p)
        assert g("rev-parse",h+"^")==prev
        added=g("diff-tree","--no-commit-id","--name-only","-r",h,"--","experiments/expel_9").splitlines()
        # Phase C binds its data/coverage outputs; the subsequent algorithm freeze binds the final executable code.
        bound=[k for k in added if "/outputs/" in k] if name=="phase_C_before_learning" else added
        out.append(dict(stage=name,commit=h,files=bound,changed_in_commit=added));prev=h
    put(OUT/"publication_stages.json",out)
def cost():
    import numpy,sklearn,scipy
    times={p.stem:get(p) for p in sorted((OUT/"costs").glob("*.json"))}
    man=get(OUT/"embedding/manifest.json")
    fits={s:{k:get(OUT/"models"/s/(k+"_fit.json"))["seconds"] for k in ("state","progress")} for s in SPLITS}
    pred={s:{k:get(OUT/"forecasts"/s/(k+"_cost.json"))["seconds"] for k in ("state","progress")} for s in SPLITS}
    put(OUT/"cost_summary.json",dict(timings=times,data_and_packet_seconds=sum(times[k]["seconds"] for k in ("graph","labels","phase_c","splits","state_texts")),
        new_MPNet_unique_texts=man["missing"],reused_E7_texts=man["reused_e7_input_keys"],new_native_segments=man["segments"],
        native_wall_seconds=times["native"]["wall_seconds"],native_shard_worker_seconds=man["sum_native_shard_seconds"],
        fit_seconds=fits,predict_seconds=pred,total_fit_seconds=sum(sum(x.values()) for x in fits.values()),
        total_predict_seconds=sum(sum(x.values()) for x in pred.values()),new_state_maps=3,new_state_ridge_heads=3,new_pre_action_ridge_heads=3,
        state_ridge_coefficients_per_split=513,action_ridge_coefficients_per_split=512,
        new_Qwen_generation_calls=0,new_environment_executions=0,new_online_games=0,
        E7_retraining=0,E8_reruns=0,extra_token_budget=False,python=platform.python_version(),numpy=numpy.__version__,
        scipy=scipy.__version__,sklearn=sklearn.__version__,scope="Scientific workers' elapsed times. Native verification, numerical replay, Git and network are separate."))
def inventory():
    ns=[p.relative_to(HERE).as_posix() for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and
        p.name!="release_manifest.json" and not p.name.endswith(".tmp")]
    put(OUT/"release_manifest.json",dict(entries=len(ns),files=hashes(HERE,ns)))
if __name__=="__main__":{"stages":history,"cost":cost,"inventory":inventory}[sys.argv[1]]()
