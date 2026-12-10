"""Custodian: build a forest from complete executed paths, preserving all prefix and source proofs."""
from collections import defaultdict
import time
from common9 import *

def build():
    tic=time.perf_counter(); cp=get(OUT/"checkpoint_manifest.json")
    names=["transition_dataset.jsonl.gz","source_episode_index.jsonl.gz","game_identities.json"]
    check(E7,{k:cp["E7"][k] for k in names})
    check(E8,{k:cp["E8"][k] for k in ("continuation_paths.jsonl.gz","value_dataset.jsonl.gz")})
    tr=unique_dict(lines(E7/names[0]),"transition_id"); epi=unique_dict(lines(E7/names[1]),"episode_hash"); gi=get(E7/names[2])
    conditions=unique_dict(lines(E8/"value_dataset.jsonl.gz"),"transition_id")
    nodes={};refs={};seen=set();edge_ids=set()
    def node(g,t,r,p,b,parent,won,done):
        visible_id=tag([g,r,b]);key=tag([g,r,visible_id,p])
        if key not in nodes:
            nodes[key]=dict(state_id=key,game_id=g,t=t,reset_hash=r,verified_prefix_hash=p,visible_state_id=visible_id,
                depth=len(b["executed_history"]),before_state=b,parent_state_id=parent,current_receipt_won=won,
                current_receipt_done=done,out={},source_path_ids=set(),source_episode_refs=set(),paths_ending_here=set())
        v=nodes[key];assert (v["before_state"],v["parent_state_id"],v["current_receipt_won"],v["current_receipt_done"])==(b,parent,won,done)
        return v
    for z in lines(E8/"continuation_paths.jsonl.gz"):
        g,t,r,pid=z["game_id"],z["t"],z["reset_sha256"],z["path_id"];ids=z["transition_ids"];events=z["actual_actions_and_feedback"]
        assert len(ids)==len(events)>0 and gi[g]["reset_sha256"]==r and tag([g,r,[tag(e) for e in events]])==pid
        src=sorted(q["episode_hash"] for q in z["source_receipt_refs"])
        for q in z["source_receipt_refs"]:
            ep=epi[q["episode_hash"]];assert ep["transitions"]==ids and ep["game_id"]==g and ep["success"]==z["terminal_outcome"]
            assert ep["termination"]==q["termination_reason"] and sorted(s["locator"] for s in ep["sources"])==sorted(q["locators"])
            assert ep["episode_hash"] not in seen;seen.add(ep["episode_hash"])
        first=tr[ids[0]]["before"];assert not first["executed_history"];pref=tag([g,r])
        v=node(g,t,r,pref,first,None,False,False); chain=[v["state_id"]]
        v["source_path_ids"].add(pid);v["source_episode_refs"].update(src)
        for i,(k,event) in enumerate(zip(ids,events,strict=True),1):
            et=tr[k];cond=conditions[k];a=event["actual_dispatched_action"];obs=event["visible_observation"];rec=event["receipt_sha256"];b=et["before"]
            assert cond["decision_state_id"]==v["state_id"] and cond["verified_prefix_sha256"]==pref and cond["visible_state"]==b
            assert b==v["before_state"] and et["action"]["dispatched_command"]==a and et["after"]["visible_observation"]==obs
            assert et["provenance"]["receipt_sha256"]==rec and et["after"]["raw_environment_observation"]==event["raw_environment_observation"]
            assert not v["current_receipt_won"] and not v["current_receipt_done"]
            hist=b["executed_history"]+[dict(step=i,dispatched_command=a,visible_observation=obs)]
            nxt=dict(task=b["task"],initial_observation=b["initial_observation"],latest_observation=obs,executed_history=hist)
            pref=tag([pref,a,obs,rec]);u=node(g,t,r,pref,nxt,v["state_id"],et["after"]["won"],et["after"]["done"])
            edge=dict(action=a,input_id=et["input_id"],transition_id=k,condition_id=cond["condition_id"],
                state_after=u["state_id"],actual_feedback=event,no_effect=et["y_no_effect"])
            assert v["out"].setdefault(a,edge)==edge
            edge_ids.add(k);v=u;chain.append(v["state_id"]);v["source_path_ids"].add(pid);v["source_episode_refs"].update(src)
        assert v["current_receipt_won"]==z["terminal_outcome"] and pid not in refs;v["paths_ending_here"].add(pid)
        refs[pid]=dict(path_id=pid,game_id=g,t=t,reset_hash=r,terminal_success=v["current_receipt_won"],terminal_state_id=v["state_id"],
            actions=len(ids),state_ids=chain,source_receipt_refs=z["source_receipt_refs"])
    assert seen==set(epi) and set(tr)==edge_ids==set(conditions)
    for n in nodes.values():
        n["outgoing_actual_actions"]=sorted(n.pop("out").values(),key=lambda e:e["transition_id"])
        for key in ("source_episode_refs","source_path_ids","paths_ending_here"):n[key]=sorted(n[key])
    assert len(nodes)==len(edge_ids)+len(gi)
    gzrows(OUT/"progress_graph.jsonl.gz",sorted(nodes.values(),key=lambda n:(n["t"],n["depth"],n["state_id"])))
    gzrows(OUT/"witness_paths.jsonl.gz",[refs[k] for k in sorted(refs)])
    return time.perf_counter()-tic
if __name__=="__main__":put(OUT/"costs/graph.json",dict(seconds=build()))
