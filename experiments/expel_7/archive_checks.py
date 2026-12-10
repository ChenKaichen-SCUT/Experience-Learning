"""Check actual command spellings against the pinned adapter and real E6 pre-dispatch receipts."""
from collections import Counter,defaultdict
from common7 import *
def check():
    oldpath=list(sys.path);sys.path.insert(0,str(E[6].parent))
    try:from native_adapter import canon_function
    finally:sys.path[:]=oldpath
    canon=canon_function(get(E[6]/"native_adapter_witness.json"));rows=lines(OUT/"source_episode_index.jsonl.gz");perfile=defaultdict(list)
    for e in rows:
        loc=e["sources"][0]["locator"];name,sep,num=loc.partition("#");perfile[name].append((e,int(num) if sep else None))
    c=Counter();ends=Counter();missing=[]
    for file,items in perfile.items():
        p=ROOT/file;data=lines(p) if items[0][1] is not None else objgz(p)
        for e,num in items:
            z=data[num-1] if num is not None else data;ep=z.get("episode",z);assert tag(ep)==e["episode_hash"];ends[ep["termination_reason"]]+=1
            tr=ep["trajectory"];c["episodes"]+=1;c["without_environment_steps"]+=not tr
            for s in tr:
                if "dispatched" not in s or "environment" not in s:missing.append(dict(locator=file,line=num,step=s["step"],reason="no dispatched command or no raw receipt"));continue
                c["checked_dispatches"]+=1;oa,d=canon(s["official_action"]);assert d==s["dispatched"] and oa==s["official_action"]
                c["native_wire_differs_from_official_spelling"]+=oa!=d
            if ep.get("reviews") is not None:
                ev=[q for q in ep["physical_events"] if q["kind"]=="actual_action"]
                for s,r,a in zip(tr,ep["reviews"],ev,strict=True):
                    assert r["final_dispatch_spelling"]==s["dispatched"]==a["command"] and a["reply_sha256"]==tag(s["environment"]) and a["ready_sha256"]==tag(r);c["E6_pre_dispatch_hashes"]+=1;c["E6_replaced_dispatches"]+=r["changed_action"]
    assert not missing
    return dict(counts=dict(c),terminal_reasons=dict(ends),missing_or_unverifiable=missing,interpretation="Source locators prove dispatched commands; incomplete native proposals have no step and are not labeled.")
if __name__=="__main__":put(OUT/"archive_checks.json",check())
