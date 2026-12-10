"""Independently audit every released suffix against pre-ExpeL-7 original episode payloads."""
import gzip
import json
from collections import defaultdict, Counter
from common8 import *
from engineering.temporal import opening

def audit():
    data=lines(OUT/"value_dataset.jsonl.gz"); rows={r["condition_id"]:r for r in data}
    episode_index=lines(OLDOUT/"source_episode_index.jsonl.gz")
    files=defaultdict(dict)
    for e in episode_index:
        for src in e["sources"]:
            path,_,n=src["locator"].partition("#"); pos=int(n) if n else 0
            assert pos not in files[path]; files[path][pos]=e
    source_files={name:fh(ROOT/name) for name in sorted(files)}
    # Store exact sequences and source membership, independent of published continuation IDs.
    tails={}; reasons={}; claimed={}
    for r in data:
        k=r["condition_id"]; tails[k]={}; reasons[k]={}; claimed[k]={}
        for c in r["distinct_continuations"]:
            seq=tuple((z["actual_dispatched_action"],z["visible_observation"],z["receipt_sha256"]) for z in c["actual_subsequent_actions_and_feedback"])
            assert seq not in tails[k]
            tails[k][seq]=c["terminal_outcome"]; reasons[k][seq]=set(c["termination_reasons"])
            claimed[k][seq]=set(c["source_episode_hashes"])
    evidence=defaultdict(dict); members=defaultdict(lambda:defaultdict(set)); stops=defaultdict(lambda:defaultdict(set))
    seen=set(); steps=0; locators=0
    def visit(w,e):
        nonlocal steps,locators
        ep=w.get("episode",w);h=tag(ep);assert h==e["episode_hash"];locators+=1
        if h in seen:return
        seen.add(h);g=ep["game_id"];reset=tag(ep["initial"]);task,initial=opening(ep["initial"]);history=[]
        won=ep["success"];reason=ep["termination_reason"];assert (g,won,reason)==(e["game_id"],e["success"],e["termination"])
        actions=ep["trajectory"];assert len(actions)==len(e["transitions"])
        seq=[(a["dispatched"],a["actor_feedback"],tag(a["environment"])) for a in actions]
        prefix=tag([g,reset]);assert not actions or actions[-1]["environment"]["won"]==won
        for j,(a,(cmd,visible,receipt)) in enumerate(zip(actions,seq,strict=True)):
            before=dict(task=task,initial_observation=initial,executed_history=history,
                        latest_observation=history[-1]["visible_observation"] if history else initial)
            state=tag([g,reset,before]); ds=tag([g,reset,state,prefix]); key=tag([ds,cmd])
            r=rows[key];fx=r["observed_immediate_effect"]
            assert r["transition_id"]==e["transitions"][j] and r["visible_state"]==before
            assert r["decision_step"]==a["step"] and fx["receipt_sha256"]==receipt and fx["visible_observation"]==visible
            assert fx["raw_environment_observation"]==a["environment"]["observation"] and h in r["source_receipt_refs"]
            tail=tuple(seq[j+1:]);assert evidence[key].setdefault(tail,won)==won
            members[key][tail].add(h);stops[key][tail].add(reason)
            history.append(dict(step=j+1,dispatched_command=cmd,visible_observation=visible))
            prefix=tag([prefix,cmd,visible,receipt]);steps+=1
    for name,positions in sorted(files.items()):
        op=gzip.open if name.endswith(".gz") else open
        with op(ROOT/name,"rb") as f:
            if 0 in positions:assert len(positions)==1;visit(json.load(f),positions[0])
            else:
                found=set()
                for n,line in enumerate(f,1):
                    if n in positions:visit(json.loads(line),positions[n]);found.add(n)
                assert found==set(positions)
    assert set(e["episode_hash"] for e in episode_index)==seen
    assert dict(evidence)==tails and dict(members)==claimed and dict(stops)==reasons
    for k,ts in evidence.items():
        r=rows[k];w=sum(ts.values())
        assert (w,len(ts)-w,w/len(ts))==(r["observed_success_count"],r["observed_failure_count"],r["observed_success_fraction"])
    return dict(raw_files=len(source_files),raw_bytes=sum((ROOT/k).stat().st_size for k in source_files),
                raw_locators=locators,unique_episode_payloads=len(seen),original_dispatched_positions=steps,
                conditions=len(rows),distinct_condition_tails=sum(map(len,evidence.values())),
                proof="Exact source membership, ordered executed suffixes, receipt hashes, stop reasons and terminal classes all match."),source_files

if __name__=="__main__":
    evidence,files=audit();put(OUT/"raw_receipt_audit.json",evidence);put(OUT/"raw_receipt_files.json",files);print(evidence,flush=True)
