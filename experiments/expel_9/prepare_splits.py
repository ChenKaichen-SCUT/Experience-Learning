"""Create separate learning packets per task. Forecasting needs neither of the label packets."""
import time
from common9 import *

def prepare():
    tic=time.perf_counter();ref=get(E7/"split_manifest.json")["plans"];old=get(E8/"value_split_manifest.json")["plans"]
    nodes=lines(OUT/"state_distance_labels.jsonl.gz");ps=lines(OUT/"progress_candidate_pairs.jsonl.gz")
    assert get(OUT/"progress_dataset_summary.json")["phase_C"]["training_permitted"]
    plans={}
    for s,p in ref.items():
        tr=set(p["train_games"]);te=set(p["test_games"]);assert not tr&te and tr==set(old[s]["train_games"]) and te==set(old[s]["test_games"])
        ds=sorted([dict(state_id=n["state_id"],game_id=n["game_id"],distance=n["distance"]) for n in nodes
            if n["game_id"] in tr and n["distance"] is not None],key=lambda n:n["state_id"])
        pp=sorted([dict(pair_id=r["pair_id"],game_id=r["game_id"],parent=r["parent"],a=r["A"]["input_id"],b=r["B"]["input_id"],
            gap=r["relative_progress_A_B"]) for r in ps if r["game_id"] in tr and r["relative_progress_A_B"] is not None],key=lambda r:r["pair_id"])
        files={k:"training/"+s+"/"+k+".jsonl.gz" for k in ("state","progress")}
        for k,rows in (("state",ds),("progress",pp)):gzrows(OUT/files[k],rows)
        plans[s]=dict(train_games=sorted(tr),test_games=sorted(te),train_cohorts=p["train_cohorts"],test_cohort=p["test_cohort"],
            training_exclusions=p["training_exclusions"],training={k:fh(OUT/v) for k,v in files.items()},
            finite_learning_states=len(ds),learning_state_games=len({r["game_id"] for r in ds}),learning_pairs=len(pp),
            learning_pair_games=len({r["game_id"] for r in pp}),test_all_state_inputs=sum(n["game_id"] in te for n in nodes),
            test_all_action_inputs=p["test_inputs"])
    put(OUT/"progress_split_manifest.json",dict(plans=plans,expel7=fh(E7/"split_manifest.json"),expel8=fh(E8/"value_split_manifest.json")))
    return time.perf_counter()-tic
if __name__=="__main__":put(OUT/"costs/splits.json",dict(seconds=prepare()))
