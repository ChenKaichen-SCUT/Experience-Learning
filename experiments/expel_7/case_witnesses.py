"""Descriptive post-forecast examples chosen by a published rule, without editing any predictor."""
from common7 import *
def make():
    assert (OUT/"prediction_freeze.json").exists()
    rows=lines(OUT/"candidate_effect_pairs.jsonl.gz");trows=lines(OUT/"terminal_contrast_results.jsonl.gz")
    trans={r["transition_id"]:r for r in lines(OUT/"transition_dataset.jsonl.gz")};picked={}
    for label,correct in (("N_largest_correct_gap",True),("N_largest_reversed_gap",False)):
        pairs=[r for r in rows if r["split"]=="UV_N" and r["A"]["y_no_effect"]!=r["B"]["y_no_effect"] and r["scores"]["M2"]["risk_order_score"]==float(correct)]
        if not pairs:continue
        def gap(q):return abs(q["scores"]["M2"]["p_A"]-q["scores"]["M2"]["p_B"])
        q=min(pairs,key=lambda r:(-gap(r),tag([42,r["pair_id"]])));picked[label]=dict(pair=q,before=trans[q["A"]["transition_id"]]["before"])
    cand=[r for r in trows if r["cell"]=="success_only_no_effect" and r["models"]["M2"]["immediate_order_score"]==1.]
    if cand:
        r=min(cand,key=lambda r:tag([42,r["contrast_id"]]));a,b=[trans[r[k+"_transition"]] for k in ("success","failure")]
        picked["immediate_order_correct_lower_risk_loses"]=dict(contrast=r,before=a["before"],success_branch=dict(action=a["action"],after=a["after"]),failure_branch=dict(action=b["action"],after=b["after"]))
    return picked
if __name__=="__main__":put(OUT/"case_witnesses.json",make())
