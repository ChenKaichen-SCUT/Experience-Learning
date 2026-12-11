"""Trace every displayed choice and observed outcome to the original E0–E6 environment receipt."""
from common13 import *
from source_audit import select, audit

def compute(record=False):
    episodes={r["episode_hash"]:r for r in stream(E[7]/"source_episode_index.jsonl.gz")}
    used={key for r in stream(OUT/"retrieved_evidence.jsonl.gz") for s in r["sources"] for key in s["experience_ids"]}
    bank={r["experience_id"]:r for r in stream(BANK) if r["experience_id"] in used}
    assert set(bank)==used
    path=OUT/"retrieved_source_audit.json"
    witnesses=select(episodes,bank) if record else get(path)["witnesses"]
    result=audit(episodes,bank,witnesses)
    if record:locked(path,result)
    else:assert result==get(path)
    return result
if __name__=="__main__":compute(True)
