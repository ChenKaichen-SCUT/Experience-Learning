"""Post-freeze evaluation. None of these modules are imported by the isolated worker."""
import time
from evaluate_offline import evaluate
from io3 import OUT, jl, put
from score_efficiency import efficiency
from signals3 import diagnostics
from statistics3 import metrics
from abstention_audit import audit
from condition_shift import investigate


def analyze():
    start=time.perf_counter()
    truth,rows=evaluate()
    metrics(truth,rows)
    diagnostics(truth,jl(OUT/"selection_predictions.jsonl"))
    audit(truth,jl(OUT/"selection_predictions.jsonl"))
    investigate(truth)
    efficiency(truth)
    put(OUT/"evaluation_timing.json",dict(wall_seconds=time.perf_counter()-start,
        scope="Post-freeze receipt joins, paired inference, predictive diagnostics and data-efficiency replay."))
    print("Verified prediction freeze and completed all offline replays.",flush=True)


if __name__=="__main__":
    analyze()
