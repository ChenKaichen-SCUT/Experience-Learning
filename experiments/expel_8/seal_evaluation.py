"""Bind the independent outcome evaluation to its prior forecast and dataset snapshots."""
from common8 import *

SCORED=("metrics_summary.json","candidate_value_comparison.csv","candidate_game_metrics.csv","calibration.csv",
        "terminal_contrast_results.jsonl.gz","failure_evidence.json")
def seal():
    put(OUT/"evaluation_freeze.json",dict(stage="evaluation complete before interpretation",prediction_freeze=fh(OUT/"prediction_freeze.json"),
        dataset=fh(OUT/"value_dataset.jsonl.gz"),outputs=digest_files(OUT,SCORED),
        paired_game_resamples=10000,seed=42))

if __name__=="__main__": seal()
