"""Serialization adapter for frozen evaluator outputs; the numerical evaluation is unchanged."""
import numpy as np
from common7 import *
def native(x):
    if isinstance(x,np.generic):return x.item()
    if isinstance(x,dict):return {k:native(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [native(v) for v in x]
    return x
def main():
    from analyze_results import analyze
    tic=time.perf_counter();a,b,c=analyze(write=False)
    for k,v in a.items():put(OUT/(k+".json"),native(v))
    for k,v in b.items():gzrows(OUT/(k+".jsonl.gz"),(native(x) for x in v))
    for k,v in c.items():csvout(OUT/(k+".csv"),v)
    from case_witnesses import make
    put(OUT/"case_witnesses.json",make());put(WORK/"evaluation_time.json",time.perf_counter()-tic);print("Evaluated all frozen forecasts:",native(a["metrics_summary"]["gates"]),flush=True)
if __name__=="__main__":main()
