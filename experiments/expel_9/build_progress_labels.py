"""Compute witnessed distances by exact path membership and check them by reverse tree recursion."""
from collections import defaultdict,Counter
from itertools import combinations
from statistics import median
import time
from common9 import *

def build():
    tic=time.perf_counter()
    graph=lines(OUT/"progress_graph.jsonl.gz"); paths=unique_dict(lines(OUT/"witness_paths.jsonl.gz"),"path_id")
    labels={};edges=[];pairs=[];expected={}
    for r in csvrows(E8/"candidate_value_comparison.csv"):expected[r["pair_id"]]=r
    for n in sorted(graph,key=lambda n:-n["depth"]):
        sid=n["state_id"];d=n["depth"];ws=[]
        for pid in n["source_path_ids"]:
            p=paths[pid];assert p["state_ids"][d]==sid
            if p["terminal_success"]:
                ws.append(dict(path_id=pid,remaining_actions=p["actions"]-d,success_state=p["terminal_state_id"],
                    source_episode_hashes=[q["episode_hash"] for q in p["source_receipt_refs"]]))
        ws.sort(key=lambda w:(w["remaining_actions"],w["path_id"])); D=ws[0]["remaining_actions"] if ws else None
        candidates=n["outgoing_actual_actions"];kids=[labels[e["state_after"]]["distance"] for e in candidates];known=[x for x in kids if x is not None]
        dp=0 if n["current_receipt_won"] else 1+min(known) if known else None
        assert dp==D and (D==0)==n["current_receipt_won"]
        if n["current_receipt_won"]:assert n["paths_ending_here"] and not candidates
        lens=[w["remaining_actions"] for w in ws]
        labels[sid]=dict(state_id=sid,game_id=n["game_id"],t=n["t"],depth=d,distance=D,success_witnesses=ws,
            success_witness_count=len(ws),failure_path_count=len(n["source_path_ids"])-len(ws),max_distance=max(lens) if lens else None,
            median_distance=median(lens) if lens else None,environment_terminal=n["current_receipt_done"] or n["current_receipt_won"],
            policy_or_env_path_stops=len(n["paths_ending_here"]),state_has_outgoing=bool(candidates))
        for e in candidates:
            ch=labels[e["state_after"]];v=ch["distance"];delta=None if D is None or v is None else D-v
            assert delta is None or delta<=1
            edges.append(dict(t=n["t"],game_id=n["game_id"],state_before=sid,state_after=e["state_after"],depth=d,
                input_id=e["input_id"],transition_id=e["transition_id"],condition_id=e["condition_id"],
                action=e["action"],actual_feedback=e["actual_feedback"],no_effect=e["no_effect"],
                D_before=D,D_after=v,progress_delta=delta,parent_minimum_witness=(ws[0]["path_id"] if ws else None),
                child_success_witnesses=[w["path_id"] for w in ch["success_witnesses"]]))
        for a,b in combinations(candidates,2):
            pid=tag([n["game_id"],n["visible_state_id"],n["verified_prefix_hash"],a["transition_id"],b["transition_id"]])
            old=expected.pop(pid);r=dict(pair_id=pid,game_id=n["game_id"],t=n["t"],parent=sid,depth=d,split=old["split"])
            for k,e in (("A",a),("B",b)):
                z=labels[e["state_after"]];assert e["input_id"]==old[k+"_input_id"] and z["success_witness_count"]==int(old[k+"_won"])
                r[k]=dict(input_id=e["input_id"],condition_id=e["condition_id"],child=e["state_after"],transition_id=e["transition_id"],
                    action=e["action"],no_effect=e["no_effect"],D=z["distance"],max=z["max_distance"],median=z["median_distance"],
                    success_witnesses=[dict(path_id=w["path_id"],length=w["remaining_actions"]) for w in z["success_witnesses"]])
            aa,bb=r["A"],r["B"]
            r["relative_progress_A_B"]=None if aa["D"] is None or bb["D"] is None else bb["D"]-aa["D"]
            r["feedback_stratum"]="different" if aa["no_effect"]!=bb["no_effect"] else "both_no_effect" if aa["no_effect"] else "both_other"
            pairs.append(r)
    assert not expected
    gzrows(OUT/"state_distance_labels.jsonl.gz",[labels[n["state_id"]] for n in graph])
    gzrows(OUT/"transition_progress_labels.jsonl.gz",sorted(edges,key=lambda x:(x["t"],x["depth"],x["transition_id"])))
    gzrows(OUT/"progress_candidate_pairs.jsonl.gz",sorted(pairs,key=lambda x:(x["t"],x["pair_id"])))
    return time.perf_counter()-tic
if __name__=="__main__":put(OUT/"costs/labels.json",dict(seconds=build()))
