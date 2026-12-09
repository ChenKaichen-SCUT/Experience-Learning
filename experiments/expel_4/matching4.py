"""Feature-only prediction packets. Outcomes are confined to the approved learning records."""
import json
import subprocess
import sys
from shared4 import HERE,OUT,THREE,fh,get,gz,pack,tag,ungz

START_METHODS=[["Global","I","global",0],["Original-Kernel","I","kernel",0],*[["Local-"+str(k),"I","local",k] for k in (1,3,5)]]
STATE_METHODS=[["Global","I","global",0],["I-Kernel","I","kernel",0],["D-Kernel","D","kernel",0],
               ["I-Local5","I","local",5],["D-Local5","D","local",5]]

def dispatch(train,train_ids,queries,contexts,distances,methods):
    permitted=set(train_ids)
    assert not permitted&{q["t"] for q in queries}
    learn={t:contexts[t] for t in sorted(permitted)}
    projected={}
    for view,dist in distances.items():
        train_keys={v[view] for v in learn.values()}
        needed=train_keys|{q["ctx"][view] for q in queries if q["live"]}
        projected[view]={k:{j:dist[k][j] for j in sorted(train_keys)} for k in sorted(needed)}
    data=dict(train=[r for r in train if r["t"] in permitted],context=learn,train_contexts=sorted(permitted),
        queries=queries,distances=projected,methods=methods)
    proc=subprocess.run([sys.executable,"-I","-S",str(HERE/"dynamic_selector.py")],input=pack(data),capture_output=True)
    if proc.returncode: raise RuntimeError(proc.stderr.decode(errors="replace"))
    return dict(packet_sha256=tag(data),train_ids=sorted(permitted),learning_record_ids=[f["id"] for f in data["train"]],
                **json.loads(proc.stdout))

def query(t,slot,v,ctx,live=True):
    return dict(t=t,slot=slot,comp=v["static_hashes"][1 if slot==1 else 0],ctx=ctx,live=live,
        candidates=[[r["content"],[r["distance"],r["document_rank"],r["non_shortest"]]] for r in v["candidates"]])
