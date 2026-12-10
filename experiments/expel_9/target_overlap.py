"""Post-evaluation descriptive overlap of the two already sealed targets, with no model changes."""
from common9 import *

def run(write=True):
    assert fh(OUT/"metrics_summary.json")==get(OUT/"evaluation_freeze.json")["outputs"]["metrics_summary.json"]
    val={r["pair_id"]:r for r in csvrows(E8/"candidate_value_comparison.csv")}
    ps=lines(OUT/"progress_candidate_pairs.jsonl.gz");result={}
    for s in SPLITS:
        both=[];n=nt=0
        for r in ps:
            if r["split"]!=s:continue
            q=val[r["pair_id"]];p=r["relative_progress_A_B"];v=int(q["truth_order_A_minus_B"])
            n+=bool(p);nt+=bool(v)
            if p and v:both.append(dict(pair_id=r["pair_id"],t=r["t"],game_id=r["game_id"],observed_gap=p,terminal_fraction_order=v,same=p*v>0))
        result[s]=dict(progress_unequal=n,terminal_fraction_unequal=nt,intersection=len(both),same_order=sum(x["same"] for x in both),
            opposite_order=sum(not x["same"] for x in both),games=len({x["game_id"] for x in both}),joins=both)
    if write:put(OUT/"target_overlap.json",result)
    return result
if __name__=="__main__":run()
