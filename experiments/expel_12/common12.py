"""Isolated artifacts, sealed input paths and the shared native runtime."""
import os, sys, time, json, subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
E=[HERE.parent/f"expel_{i}"/"outputs" for i in range(12)]
sys.path[1:1]=[str(E[i].parent) for i in (11,10,7,6)]
from common7 import tag,th,sha,fh,pack,raw,put,get,gzrows,csvrows,csvout,lines,locked,envpaths
from common10 import jl,stream,zipped,unz,append,rel,git,MILE
BASE="528704960ac4ae278d2b18878896f033bb34fd9f"
OUT=Path(os.environ.get("EXPEL12_OUT",HERE/"outputs")).resolve()
WORK=Path(os.environ.get("EXPEL12_WORK",ROOT/".local/expel12")).resolve()
GROUPS={"first_high":["X004","X009","X010","X012","X013","X024","X026","X032"],
        "never_high":["X005","X016","X017","X019","X025","X029","X030"]}
ARMS=("G0","G1")
MODEL=E[7]/"models/UV_N/M2/parameters.npz"
PARAM_SHA="e400e7ddfcf030e867dfa8f2bcf8d016f9e54e42e68605b176049bf398c80323"
def files(paths):return {rel(p):fh(p) for p in sorted(set(paths))}
def verify_files(m):
    for k,h in m.items():assert fh(ROOT/k)==h,k
def runtime():
    sys.path.extend(envpaths())
    import shared4,world4
    WORK.mkdir(exist_ok=True,parents=True)
    shared4.WORK=world4.WORK=WORK
    shared4.OUT=OUT
    return shared4.configure()
def states():return get(OUT/"diagnostic_state_manifest.json")["states"]
def oldpath(t,arm="A"):return E[11]/"episodes"/arm/(t+".json.gz")
def archive(t,arm="A"):return unz(oldpath(t,arm))
def commands():
    from native_adapter import portable_parser,canon_function
    w=get(E[6]/"native_adapter_witness.json")
    return portable_parser(w),canon_function(w)
def feedback(s):
    from engineering.temporal import feedback_label
    return bool(feedback_label({"raw_environment_observation":s["environment"]["observation"]}))
def plain(s):return {k:v for k,v in s.items() if k!="environment_seconds"}
def chain(g,r,prefix):
    h=tag([g,r])
    for s in prefix:h=tag([h,s["dispatched"],s["actor_feedback"],tag(s["environment"])])
    return h
