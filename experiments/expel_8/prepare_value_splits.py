"""Custodian publishes isolated training packets; prediction routes solely by pre-existing input IDs."""
from collections import Counter
import time
from common8 import *

def prepare():
    tick=time.perf_counter()
    rows=lines(OUT/"value_dataset.jsonl.gz")
    old=get(OLDOUT/"split_manifest.json")["plans"]; games=get(OLDOUT/"game_identities.json")
    plans={}
    for s in SPLITS:
        p=old[s]; a,b=map(set,(p["train_games"],p["test_games"]))
        assert not a&b and all(games[g]["cohort"] in p["train_cohorts"] for g in a)
        assert {games[g]["initial_text_sha256"] for g in a}.isdisjoint(games[g]["initial_text_sha256"] for g in b)
        train=[]; test=[]
        for r in rows:
            g=r["game_id"]
            if g in a:
                train.append(dict(game_id=g,state=r["decision_state_id"],condition=r["condition_id"],
                    input_id=r["input_id"],transition_id=r["transition_id"],success=r["observed_success_count"],failure=r["observed_failure_count"],
                    no_effect=r["observed_immediate_effect"]["explicit_no_effect"]))
            if g in b: test.append(r["input_id"])
        assert {r["game_id"] for r in train}==a and len(set(test))==p["test_inputs"]
        path=OUT/"training"/(s+".jsonl.gz"); gzrows(path,train)
        plans[s]=dict(train_games=sorted(a),test_games=sorted(b),training_exclusions=p["training_exclusions"],
            train_cohorts=p["train_cohorts"],test_cohort=p["test_cohort"],train_conditions=len(train),
            test_conditions=len(test),test_unique_inputs=len(set(test)),train_packet_sha256=fh(path),
            test_feature_sha256=fh(OLDOUT/"features"/(p["test_cohort"]+".jsonl.gz")))
    put(OUT/"value_split_manifest.json",dict(plans=plans,source_split_sha256=fh(OLDOUT/"split_manifest.json"),
        value_dataset_sha256=fh(OUT/"value_dataset.jsonl.gz"),paths_sha256=fh(OUT/"continuation_paths.jsonl.gz")))
    return time.perf_counter()-tick
if __name__=="__main__":
    put(OUT/"costs/split.json",{"seconds":prepare()})
