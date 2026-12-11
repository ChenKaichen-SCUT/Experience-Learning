"""Independently inspect original E0–E6 raw receipts for all retrieved choices and each reported outcome."""
from collections import defaultdict
from common12 import *
from retrieve_action_evidence import source_state
from engineering.temporal import facts
def inventories():
    e={q["episode_hash"]:q for q in stream(E[7]/"source_episode_index.jsonl.gz")}
    used={eid for q in stream(OUT/"retrieved_evidence.jsonl.gz") for s in q["sources"] for eid in s["experience_ids"]}
    b={r["experience_id"]:r for r in stream(OUT/"action_experience_bank.jsonl.gz") if r["experience_id"] in used}
    assert set(b)==used
    return e,b
def select(e,b):
    ws=[]
    for k,x in sorted(b.items()):
        for outcome in x["observed_terminal_outcomes"]:
            refs=[(s["locator"],h) for h in x["source_receipt_refs"]["episode_hashes"] if e[h]["success"]==outcome for s in e[h]["sources"]]
            loc,h=min(refs,key=lambda item:((ROOT/item[0].split("#")[0]).stat().st_size,*item))
            ws.append(dict(experience_id=k,outcome=outcome,locator=loc,episode_hash=h))
    return ws
def audit(e,b,ws):
    expect={(k,w) for k,r in b.items() for w in r["observed_terminal_outcomes"]}
    assert expect=={(q["experience_id"],q["outcome"]) for q in ws} and len(ws)==len(expect)
    byfile=defaultdict(list);seen=set()
    for q in ws:
        path,_,n=q["locator"].partition("#");byfile[path].append((int(n) if n else None,q))
    for p,zs in byfile.items():
        path=ROOT/p;assert git("rev-parse",BASE+":"+p)==git("hash-object",str(path))
        needed={i for i,_ in zs}
        source={None:unz(path)} if needed=={None} else {i:obj for i,obj in enumerate(stream(path),1) if i in needed}
        for n,q in zs:
            v=source[n];ep=v.get("episode",v);r=b[q["experience_id"]];eid=q["episode_hash"]
            assert q["locator"] in {s["locator"] for s in e[eid]["sources"]} and tag(ep)==eid and eid in r["source_receipt_refs"]["episode_hashes"]
            assert ep["game_id"]==r["source_game_id"] and tag(ep["initial"])==r["reset_sha256"] and ep["success"]==ep["trajectory"][-1]["environment"]["won"]==q["outcome"]
            i=len(r["executed_history"]);ss=ep["trajectory"];assert chain(ep["game_id"],tag(ep["initial"]),ss[:i])==r["verified_prefix_hash"]
            f=list(facts(ep))[i];s=ss[i]
            assert f["before"]==source_state(r) and r["actual_action"]==s["dispatched"] and r["actual_feedback"]==s["environment"]["observation"] and r["visible_feedback"]==s["actor_feedback"]
            assert tag(s["environment"])==r["source_receipt_refs"]["receipt_sha256"] and bool(feedback(s))==r["explicit_no_effect"]
            seen.add(eid)
    return dict(unique_retrieved_choices=len(b),observed_outcome_witnesses=len(ws),distinct_raw_episodes=len(seen),files=files(ROOT/p for p in byfile),witnesses=ws)
def main(record):
    e,b=inventories();p=OUT/"retrieved_source_audit.json"
    ws=select(e,b) if record else get(p)["witnesses"]
    result=audit(e,b,ws)
    if record:locked(p,result)
    else:assert result==get(p)
    return len(b),len(ws)
if __name__=="__main__":print(main("--record" in sys.argv))
