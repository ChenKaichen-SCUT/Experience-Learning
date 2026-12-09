"""Prevent the live policy process from reading prior target archives, labels or the opposite arm."""
import os
import sys
from pathlib import Path
from common6 import HERE,OUT,ROOT,WORK,ZERO,ONE
def guard(arm):
    allowed_prior={os.path.normcase(str(p.resolve())) for p in (ZERO/"environment_info.json",ONE/"final_rules_p1.json")}
    base=os.path.normcase(str(ROOT.resolve()))+os.sep
    output=os.path.normcase(str(OUT))+os.sep;work=os.path.normcase(str(WORK))+os.sep
    readable={"pilot_manifest.json","formal_freeze.json","model_runtime.json","native_adapter_witness.json"}
    if arm=="C":readable.update(("decision_index.json.gz","decision_experience_bank.jsonl"))
    other="C" if arm=="B" else "B"
    def hook(event,args):
        if event!="open" or not isinstance(args[0],(str,bytes)):return
        fn=os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        if fn.startswith(output):
            rel=fn[len(output):].replace(os.sep,"/").lower()
            if rel.startswith("episodes/"+arm.lower()+"/") or rel in readable or rel==f".model_runtime.json.{os.getpid()}.tmp":return
            raise PermissionError("Live policy excluded from E6 path: "+rel)
        if fn.startswith(work):
            rel=fn[len(work):].replace(os.sep,"/").lower()
            if rel.startswith(("live/"+other.lower()+"/","learning/","extractions/")):raise PermissionError("Other path excluded: "+rel)
            return
        if fn in allowed_prior or not fn.startswith(base):return
        rel=fn[len(base):].replace(os.sep,"/")
        if rel.startswith("experiments/") and "/outputs/" in rel:raise PermissionError("Prior experimental outputs excluded from live policy: "+rel)
        if rel.startswith(tuple(".local/expel"+str(i)+"/" for i in range(6))) and not rel.startswith((".local/expel0/upstream/",".local/expel0/deps/")):raise PermissionError("Prior execution cache excluded from live policy: "+rel)
    sys.addaudithook(hook)
