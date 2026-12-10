"""Independent proof from original payloads: replay prefixes, source links and all witnessed suffix lengths."""
from collections import defaultdict
import gzip,json
from common9 import *
from engineering.temporal import opening,feedback_label

def verify():
    graph=lines(OUT/"progress_graph.jsonl.gz");nodes={(r["game_id"],r["reset_hash"],r["verified_prefix_hash"]):r for r in graph}
    ds=unique_dict(lines(OUT/"state_distance_labels.jsonl.gz"),"state_id"); paths=unique_dict(lines(OUT/"witness_paths.jsonl.gz"),"path_id")
    assert len(ds)==len(nodes)==len(graph)
    episodes=lines(E7/"source_episode_index.jsonl.gz");files=defaultdict(dict)
    for r in episodes:
        for src in r["sources"]:
            path,_,line=src["locator"].partition("#");n=int(line) if line else 0
            assert n not in files[path];files[path][n]=r
    h=get(E8/"raw_receipt_files.json");assert set(h)==set(files)
    members=defaultdict(set);witness=defaultdict(dict);path_eps=defaultdict(set);seen=set();positions=0
    def visit(item,r):
        nonlocal positions
        ep=item.get("episode",item);eh=tag(ep);assert eh==r["episode_hash"]
        if eh in seen:return
        seen.add(eh);g=ep["game_id"];reset=tag(ep["initial"]);pref=tag([g,reset]);first=ep["initial"];goal,init=opening(first)
        tr=ep["trajectory"];won=(tr[-1]["environment"] if tr else first)["won"];assert won==ep["success"]==r["success"]
        hist=[];keys=[];evs=[]
        for i in range(len(tr)+1):
            node=nodes[g,reset,pref];sid=node["state_id"];keys.append(sid);members[sid].add(eh)
            if i==0:assert (node["current_receipt_done"],node["current_receipt_won"])==(first["done"],first["won"])
            assert node["depth"]==i and node["before_state"]==dict(task=goal,initial_observation=init,executed_history=hist,
                  latest_observation=hist[-1]["visible_observation"] if hist else init)
            if i==len(tr):break
            a=tr[i];env=a["environment"];receipt=tag(env);cmd=a["dispatched"];obs=a["actor_feedback"]
            event=dict(actual_dispatched_action=cmd,visible_observation=obs,raw_environment_observation=env["observation"],receipt_sha256=receipt)
            edge=next(x for x in node["outgoing_actual_actions"] if x["action"]==cmd)
            assert edge["actual_feedback"]==event and edge["no_effect"]==feedback_label({"raw_environment_observation":env["observation"]})
            assert edge["transition_id"]==r["transitions"][i]
            pref=tag([pref,cmd,obs,receipt]);nxt=nodes[g,reset,pref]
            assert nxt["state_id"]==edge["state_after"] and nxt["current_receipt_won"]==env["won"] and nxt["current_receipt_done"]==env["done"]
            hist.append(dict(step=i+1,dispatched_command=cmd,visible_observation=obs));evs.append(tag(event));positions+=1
        pid=tag([g,reset,evs]);path_eps[pid].add(eh);p=paths[pid]
        assert p["terminal_success"]==won and p["state_ids"]==keys
        if won:
            for i,sid in enumerate(keys):assert witness[sid].setdefault(pid,len(tr)-i)==len(tr)-i
    for path,pos in sorted(files.items()):
        file=ROOT/path;assert fh(file)==h[path];op=gzip.open if path.endswith(".gz") else open
        with op(file,"rb") as f:
            if 0 in pos:assert len(pos)==1;visit(json.load(f),pos[0])
            else:
                hits=set()
                for n,line in enumerate(f,1):
                    if n in pos:visit(json.loads(line),pos[n]);hits.add(n)
                assert hits==set(pos)
    assert seen=={r["episode_hash"] for r in episodes} and set(path_eps)==set(paths)
    for pid,p in paths.items():assert {s["episode_hash"] for s in p["source_receipt_refs"]}==path_eps[pid]
    for n in graph:
        k=n["state_id"];q=ds[k];w=witness[k]
        assert set(n["source_episode_refs"])==members[k] and q["distance"]==min(w.values(),default=None)
        assert w=={z["path_id"]:z["remaining_actions"] for z in q["success_witnesses"]}
        assert all(path_eps[z["path_id"]]==set(z["source_episode_hashes"]) for z in q["success_witnesses"])
    return dict(raw_files=len(files),unique_original_episodes=len(seen),dispatched_positions=positions,distinct_complete_paths=len(paths),
        verified_visible_states=len(graph),finite_states=sum(bool(v) for v in witness.values()),distinct_success_paths=sum(p["terminal_success"] for p in paths.values()))
if __name__=="__main__":
    v=verify();put(OUT/"raw_witness_verification.json",v);print(v,flush=True)
