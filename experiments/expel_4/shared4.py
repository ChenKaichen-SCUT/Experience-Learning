"""Fixed inputs, archive conventions and paths for the state-intervention study."""
from pathlib import Path
import hashlib
import json
import os
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
for f in ("expel_0","expel_1","expel_2","expel_3"):
    sys.path.insert(0,str(HERE.parent/f))
from io3 import csvout,csvrows,dumpjl,fh,get,gz,jl,pack,put,raw,sha,tag,ungz
ZERO,ONE,TWO,THREE=[HERE.parent/f"expel_{i}"/"outputs" for i in range(4)]
START="8abc0bc5459c9250c6c27ec13a92f1375d938b64"
OUT=Path(os.environ.get("EXPEL4_OUT",HERE/"outputs")).resolve()
WORK=Path(os.environ.get("EXPEL4_WORK",ROOT/".local/expel4")).resolve()
WORK.mkdir(parents=True,exist_ok=True)
OUT.mkdir(parents=True,exist_ok=True)
def rel(p):
    return p.relative_to(ROOT).as_posix()

def fix(p,x):
    if p.exists():
        assert get(p)==x,p
    else:
        put(p,x)

def seed(*xs):
    return int(tag(list(xs)),16)

def costs(calls,refusals=()):
    return dict(responses=len(calls),requests=len(calls)+len(refusals),
        input_tokens=sum(c["response"]["usage"]["prompt_tokens"] for c in calls),
        output_tokens=sum(c["response"]["usage"]["completion_tokens"] for c in calls),
        refused_input_tokens=sum(c["receipt"]["input_tokens"] for c in refusals))

def configure():
    import games1,model,environment
    games1.RUN=environment.WORK=model.WORK=WORK
    model.OUT=OUT
    return model

def add_event(phase,**fields):
    p=WORK/(phase+"_events.jsonl")
    with p.open("ab") as f:
        f.write(pack(fields)+b"\n")
        f.flush()
        os.fsync(f.fileno())

def episode_ref(path,line,row):
    return dict(path=rel(path),line=line,episode_sha256=tag(row))

def content():
    return {r["id"]:d["task"]+"\n"+r["trajectory"] for d in get(ZERO/"retrieval_catalog.json")["docs"] for r in d["trajectories"]}

def raw_ref(ref,cache):
    import gzip
    p=ROOT/ref["path"]
    if p not in cache:
        if p.suffix==".gz":
            with gzip.open(p,"rt",encoding="utf8") as f: cache[p]=[json.loads(line) for line in f]
        else: cache[p]=jl(p)
    row=cache[p][ref["line"]-1]
    rawrow=row.get("episode",row)
    return rawrow

def historical():
    v=get(THREE/"visible_tasks.json")
    ca=jl(TWO/"experience_target_catalog.jsonl")
    files={}
    for g in ca:
        t=g["target_task_id"]
        ref=g["arms"]["E2-P1"]
        row=raw_ref(ref,files)
        assert row["task_id"]==t and row["game_id"]==v[t]["game_id"]
        yield t,g["task_identity"],v[t],row,episode_ref(ROOT/ref["path"],ref["line"],row)
