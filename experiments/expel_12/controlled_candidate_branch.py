"""Restore the native static actor using original Qwen receipts; change exactly one dispatch."""
from contextlib import ExitStack
from common12 import *
from continuation_policy import visible,ended,reason
from execution_journal import Journal
from actor_adapter import stage
def identity(st,orig,choice):
    """Condition equality covers native repeat detection, staged history, and the static policy."""
    _,canon=commands();action=choice["final_proposal"];official,dispatch=canon(action)
    assert dispatch==choice["final_dispatch"]
    changed=choice["valid_distinct"];assert changed==(dispatch!=canon(orig)[1])
    return tag([st["parent"],st["staged_before_dispatch_sha256"],"static_P1",official,dispatch,changed,action=="N/A"])
def original_choice(orig):
    return dict(final_proposal=orig,final_dispatch=commands()[1](orig)[1],valid_distinct=False)
def gmap():return {g["task_id"]:g for g in get(E[11]/"new_game_manifest.json")["games"]}
def native():
    from native_adapter import witness,step_function,canon_function
    w=get(E[6]/"native_adapter_witness.json");assert witness()==w
    return step_function(w),canon_function(w)
def restore_and_run(j,g,st,old,choice,orig,stepfn,canon,folder,archived=False):
    from branch4 import CheckedActor,World,perform,request,NativeLimit
    import upstream as off
    tic=time.perf_counter();n=st["decision_step"];pre=old["trajectory"][:n-1];init=j.reset(g)
    assert init==old["initial"] and tag(init)==st["reset_sha256"] and init["game_id"]==st["game_id"]
    first=old["trajectory"][n-1]["model_call_indices"][0]-1
    last=old["trajectory"][n-1]["model_call_indices"][-1]
    proof={};steps=[]
    class Actor(CheckedActor):
        def review_before_dispatch(self,proposal,kind):
            wire=off.wire(self.prompt_history)
            assert self.curr_step==n and proposal==orig and tag(wire)==st["staged_before_dispatch_sha256"]
            assert self.calls==old["base_calls"][:last] and [tag(c["request"]) for c in self.calls]==st["base_request_sha256"]
            assert [tag(c["response"]) for c in self.calls]==st["base_response_sha256"]
            p=stage(self,proposal,kind,dict(replacement_accepted=choice["valid_distinct"],alternative=dict(parsed=choice["final_proposal"]),final_dispatched_action=choice["final_dispatch"]),canon)
            after=off.wire(self.prompt_history)
            if not choice["valid_distinct"]:assert wire==after and p==orig
            proof.update(staged_before_sha256=tag(wire),staged_after_sha256=tag(after),base_calls_through_proposal=last,base_call_receipt_sha256=tag(self.calls),final_official=canon(p)[0],final_dispatch=canon(p)[1])
            return p
    a=Actor(World(j),folder,g,init,"E2",get(E[1]/"final_rules_p1.json")["rules"],[]);a.native=None;a.refusals=[];a.replaying=True
    a.stored=old["base_calls"] if archived else old["base_calls"][:last]
    assert request(a)["messages"][0]["content"]==old["first_base_prompt"]
    for s in pre:
        assert not ended(a,steps);v=perform(a);assert plain(v)==plain(s);steps.append(v)
    assert len(a.calls)==first and request(a)==old["base_calls"][first]["request"]
    assert a.curr_step==a.env.curr_step==n and not ended(a,steps) and tag(visible(init,steps))==st["visible_sha256"]
    assert chain(g["game_id"],tag(init),steps)==st["prefix_hash"]
    prev=a.env.last_action;proof.update(t=st["t"],parent=st["parent"],game_id=g["game_id"],reset_sha256=tag(init),prefix_hash=st["prefix_hash"],prefix_receipts=[tag(v["environment"]) for v in steps],prefix_actions=[v["dispatched"] for v in steps],remaining_before=21-n,before_request_sha256=tag(request(a)),previous_official=prev,actor_next=n,env_next=n)
    stepfn(a)
    s=dict(step=n,**a.env.last_receipt,model_call_indices=list(range(first+1,last+1)),actor_feedback=a.last_display,repeated_official_action=prev==a.env.last_action)
    assert (s["official_action"],s["dispatched"])==(proof["final_official"],choice["final_dispatch"])
    steps.append(s);proof["request_after_fork_sha256"]=tag(request(a));a.replaying=archived
    while not ended(a,steps):
        try:steps.append(perform(a))
        except NativeLimit:break
    won=bool(steps[-1]["environment"]["won"]);assert won==bool(a.env.reward) and len(steps)<=20
    return dict(t=st["t"],game_id=g["game_id"],parent=st["parent"],condition_id=identity(st,orig,choice),decision_step=n,initial=init,prefix_verification=proof,trajectory=steps,base_calls=a.calls,replayed_base_calls=last,refused_requests=a.refusals,native_capacity_receipt=a.native,termination_reason=reason(a,steps,a.native is not None),success=won,seconds=time.perf_counter()-tic)
class Archived:
    def __init__(self,ep):self.ep=ep;self.i=0
    def reset(self,g):return self.ep["initial"]
    def call(self,op,command):
        s=self.ep["trajectory"][self.i];self.i+=1;assert op=="step" and command==s["dispatched"];return s["environment"]
def originals():
    runtime();stepfn,canon=native();gs=gmap();packets={p["t"]:p["packet"] for p in lines(OUT/"generation_inputs.jsonl.gz")};out=[]
    for st in states():
        t=st["t"];old=archive(t);orig=packets[t]["original_proposal"]
        ep=restore_and_run(Archived(old),gs[t],st,old,original_choice(orig),orig,stepfn,canon,WORK/"no_generated_calls",True)
        assert [plain(s) for s in ep["trajectory"]]==[plain(s) for s in old["trajectory"]] and ep["base_calls"]==old["base_calls"] and ep["success"]==old["success"] and ep["termination_reason"]==old["termination_reason"]
        out.append(dict(t=t,source=rel(oldpath(t)),source_sha256=fh(oldpath(t)),condition_id=ep["condition_id"],proof=ep["prefix_verification"],all_original_requests=len(ep["base_calls"]),original_actions=len(ep["trajectory"])))
    return out
def collect():
    f=get(OUT/"candidate_freeze.json");verify_files(f["files"]);verify_files(get(OUT/"algorithm_freeze.json")["files"])
    results={r["t"]:r for r in stream(OUT/"candidate_generation_results.jsonl.gz")};proofs={r["t"]:r for r in lines(OUT/"original_replay_proofs.jsonl")}
    gs=gmap();model=runtime();stepfn,canon=native();records=[];proofrows=[];start=time.perf_counter()
    from world4 import worker
    with model.serving(),ExitStack() as ctx:
        assert get(OUT/"model_runtime.json")==get(E[11]/"model_runtime.json")
        workers={}
        for st in states():
            t=st["t"];r=results[t];orig=r["original_proposal"];g=gs[t];old=archive(t);pr=proofs[t];assert fh(oldpath(t))==pr["source_sha256"]
            known={pr["condition_id"]:(pr["source"],"O",pr["proof"])}
            for arm in ARMS:
                choice=r["arms"][arm];cid=identity(st,orig,choice);new=cid not in known
                if new:
                    folder=WORK/"branches"/t/cid;p=OUT/"branches"/(t+"-"+arm+".json.gz")
                    if not p.exists():
                        split=g["split"]
                        if split not in workers:workers[split]=ctx.enter_context(worker(split,"expel12-"+split))
                        j=Journal(workers[split],g,folder)
                        ep=restore_and_run(j,g,st,old,choice,orig,stepfn,canon,folder/"base")
                        ep.update(physical=lines(j.log),candidate_freeze_sha256=fh(OUT/"candidate_freeze.json"),source_arm=arm)
                        zipped(p,ep)
                    ep=unz(p);assert ep["condition_id"]==cid and ep["candidate_freeze_sha256"]==fh(OUT/"candidate_freeze.json")
                    known[cid]=(rel(p),arm,ep["prefix_verification"])
                source,owner,proof=known[cid];ep=old if owner=="O" else unz(ROOT/source);s=ep["trajectory"][st["decision_step"]-1]
                assert s["dispatched"]==choice["final_dispatch"] and proof["staged_before_sha256"]==pr["proof"]["staged_before_sha256"]
                proofrows.append(dict(t=t,arm=arm,owner=owner,source=source,**{k:v for k,v in proof.items() if k!="t"}))
                records.append(dict(t=t,group=st["group"],arm=arm,owner=owner,physical_new_condition=new,condition_id=cid,parent=st["parent"],source=source,source_sha256=fh(ROOT/source),forced_step=st["decision_step"],final_dispatch=s["dispatched"],actual_receipt_sha256=tag(s["environment"]),actual_no_effect=feedback(s),success=ep["success"],termination_reason=ep["termination_reason"],path_length=len(ep["trajectory"])))
            print("Sealed controlled pair",t,flush=True)
    jl(OUT/"controlled_execution_episodes.jsonl",records);jl(OUT/"prefix_verification.jsonl",proofrows)
    if not (OUT/"collection_time.json").exists():put(OUT/"collection_time.json",dict(seconds=time.perf_counter()-start))
    paths=[OUT/n for n in ("controlled_execution_episodes.jsonl","prefix_verification.jsonl","collection_time.json")]+list((OUT/"branches").glob("*.json.gz"))
    locked(OUT/"outcome_freeze.json",dict(candidate_freeze=fh(OUT/"candidate_freeze.json"),logical_conditions=len(records),new_paths=sum(r["physical_new_condition"] for r in records),files=files(paths)))
if __name__=="__main__":
    if sys.argv[1:]==["preflight"]:jl(OUT/"original_replay_proofs.jsonl",originals())
    else:collect()
