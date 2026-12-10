"""Recompute all sealed UV_N inputs, test swap symmetry and strict input isolation."""
import numpy as np
from common10 import *
from online_predictor import Online
from threadpoolctl import threadpool_limits
def main():
    tic=time.perf_counter();m=Online()
    action={r["input_id"]:r for r in stream(E[7]/"inputs/N.jsonl.gz")}
    P={r["input_id"]:r["P"] for r in stream(E[9]/"forecasts/UV_N/progress.jsonl.gz")}
    risk={r["input_id"]:r["p_no_effect"] for r in stream(E[7]/"predictions/UV_N/forecasts.jsonl.gz") if r["mode"]=="M2"}
    D={r["state_id"]:r["D_hat"] for r in stream(E[9]/"forecasts/UV_N/state.jsonl.gz")}
    assert action.keys()==P.keys()==risk.keys()
    err=[0.,0.,0.];pred={};raw_count=0
    for n in stream(E[7]/"transition_dataset.jsonl.gz"):
        if n["input_id"] in action:
            a=action[n["input_id"]];assert n["before"]==a["before"] and n["action"]==a["action"];raw_count+=1
    with threadpool_limits(4):
        keys=sorted(action)
        for i in range(0,len(keys),256):
            ks=keys[i:i+256];v,s=m.score([m.action_ref(action[k]["before"],action[k]["action"]["dispatched_command"]) for k in ks])
            for j,k in enumerate(ks):
                err[0]=max(err[0],abs(float(v[j])-risk[k]));err[1]=max(err[1],abs(float(s[j])-P[k]));pred[k]=float(s[j])
        nodes=[r for r in stream(E[9]/"progress_graph.jsonl.gz") if r["state_id"] in D];assert len(nodes)==len(D)
        for i in range(0,len(nodes),256):
            rs=nodes[i:i+256];ds=m.distance([m.state_ref(r["before_state"]) for r in rs])
            err[2]=max(err[2],max(abs(float(v)-D[r["state_id"]]) for r,v in zip(rs,ds,strict=True)))
        pairs=[q for q in csvrows(E[9]/"candidate_progress_comparison.csv") if q["split"]=="UV_N"]
        swaps=[]
        for q in pairs:
            x,y=[q[k+"_input"] for k in "AB"];assert action[x]["before"]==action[y]["before"]
            b=action[x]["before"];a=[action[k]["action"]["dispatched_command"] for k in (x,y)]
            direct=m.candidates(b,a);rev=m.candidates(b,list(reversed(a)))
            d=direct[0]["progress_score"]-direct[1]["progress_score"];rr=rev[0]["progress_score"]-rev[1]["progress_score"]
            assert np.sign(d)==np.sign(P[x]-P[y]) and abs(d+rr)<1e-8
            swaps.append(abs(d+rr))
    sample=action[keys[0]]
    for comp in ("after","terminal","admissible"):
        try:m.action_ref(dict(sample["before"],**{comp:"unavailable"}),sample["action"]["dispatched_command"])
        except AssertionError:pass
        else:raise AssertionError("accepted privileged field")
    assert max(err)<1e-7
    locked(OUT/"predictor_regression.json",dict(archived_action_inputs=len(action),state_inputs=len(D),actual_archived_dispatches=raw_count,swapped_pairs=len(swaps),max_swap_error=max(swaps),max_absolute_error=dict(zip(["risk","P","D"],err)),tolerance=1e-7,extraneous_fields_rejected=["after","terminal","admissible"],models=m.hashes,code=fh(HERE/"online_predictor.py")))
    put(OUT/"regression_cost.json",dict(seconds=time.perf_counter()-tic));print("Regression",len(action),len(D),err,flush=True)
if __name__=="__main__":main()

