import numpy as np
from threadpoolctl import threadpool_limits
from common11 import *
from risk_predictor import Risk
def run():
    tic=time.perf_counter();m=Risk();rows=sorted(stream(E[7]/"inputs/N.jsonl.gz"),key=lambda r:r["input_id"])
    archived={r["input_id"]:r for r in stream(E[7]/"predictions/UV_N/forecasts.jsonl.gz") if r["mode"]=="M2"}
    actual={}
    needed={r["input_id"] for r in rows}
    for r in stream(E[7]/"transition_dataset.jsonl.gz"):
        if r["input_id"] in needed:actual[r["input_id"]]=(r["before"],r["action"]["dispatched_command"])
    assert len(actual)==len(rows)==len(archived)==3795
    mx=0.;single=0.;blocked=0
    with threadpool_limits(4):
        for i in range(0,len(rows),256):
            part=rows[i:i+256];refs=[]
            for r in part:
                b,a=actual[r["input_id"]];assert b==r["before"] and a==r["action"]["dispatched_command"];refs.append(m.ref(b,a))
            out=m.batch(refs)
            mx=max(mx,max(abs(float(v)-archived[r["input_id"]]["p_no_effect"]) for r,v in zip(part,out,strict=True)))
            r=part[0];single=max(single,abs(m.predict(r["before"],r["action"]["dispatched_command"])-archived[r["input_id"]]["p_no_effect"]))
        for field in ("after","terminal_success","admissible","future_feedback"):
            try:m.ref(dict(rows[0]["before"],**{field:1}),"sample")
            except AssertionError:blocked+=1
    assert mx<=1e-7 and single<=1e-7 and blocked==4
    return dict(conditions=len(rows),model=RISK_SHA,feature_version=m.version,actual_dispatches=len(actual),max_absolute_error=mx,single_row_max_error=single,rejected_future_or_hidden_fields=blocked,tolerance=1e-7,risk_module_only=True),time.perf_counter()-tic
if __name__=="__main__":
    d,t=run();locked(OUT/"predictor_regression.json",d);put(OUT/"regression_cost.json",dict(seconds=t));print(d)
