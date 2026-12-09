"""Names, data paths and portable archive helpers. Prior experiment paths are read-only."""
import json
import os
import sys
from pathlib import Path
from functools import lru_cache

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
E4=HERE.parent/"expel_4"/"outputs"
sys.path.insert(0,str(E4.parent))
from shared4 import ZERO,ONE,TWO,THREE,costs,csvout,csvrows,dumpjl,fh,get,gz,jl,pack,put,raw,sha,tag,ungz,content
OUT=Path(os.environ.get("EXPEL5_OUT",HERE/"outputs")).resolve()
WORK=Path(os.environ.get("EXPEL5_WORK",ROOT/".local/expel5")).resolve()
START="eaacfd9ffe8e28b7da378dcdd5e7a7e9b6dec238"
OUT.mkdir(parents=True,exist_ok=True)
def lock(p,v):
    if p.exists():assert get(p)==v,p
    else:put(p,v)
def locked_lines(p,v):
    b=b"".join(pack(x)+b"\n" for x in v)
    if p.exists():assert p.read_bytes()==b,p
    else:raw(p,b)
def texthash(s):return sha(s.encode("utf8"))
def ref(p):return p.relative_to(ROOT).as_posix()
@lru_cache(None)
def catalog():return content()
@lru_cache(None)
def sources():return {r["trajectory_id"]:r for r in jl(ZERO/"experience_pool.jsonl") if r["success"]}
def src(h):
    r=sources()[h];body=catalog()[h];records=[]
    for i,s in enumerate(r["trajectory"],1):
        assert s["decision"]==i
        action=("> "+s["action"]) if s["action"] is not None else ("[ALF1 unparsed output] "+s["raw_model_output"])
        records.append(dict(step=i,original_text=action+"\n"+s["actor_feedback"],event_sha256=s["source_event_sha256"],thought=s["thought"]))
    header=r["task_description"]
    assert header+"\n"+"\n".join(s["original_text"] for s in records)==body
    return dict(id=h,opening=header,steps=records,body=body,body_sha256=texthash(body),source_sha256=r["source_sha256"])
def replaced(req,old,new):
    assert len(req["messages"])==1 and req["messages"][0]["content"].count(old)==1
    msgs=[dict(m) for m in req["messages"]];msgs[0]["content"]=msgs[0]["content"].replace(old,new,1)
    return dict(req,messages=msgs)
def pre(t):
    from prepare_decision_states import summarize
    p=E4/"test_prefixes"/(t+".json.gz");z=ungz(p)
    v=views()[t]
    return (z,*summarize(z,v,dict(file=p.relative_to(E4).as_posix(),episode_sha256=tag(z))))
@lru_cache(None)
def views():return get(E4/"test_visible_catalog.json")
def batch_dir(batch):return OUT if batch=="pilot" else OUT/"reserve"
def manifest(batch="pilot"):
    return get(OUT/"pilot_manifest.json")["selected" if batch=="pilot" else "reserve"]
def runtime():
    import shared4,world4,branch4
    shared4.OUT=OUT;shared4.WORK=world4.WORK=branch4.WORK=WORK
    WORK.mkdir(exist_ok=True,parents=True)
    return shared4.configure()
