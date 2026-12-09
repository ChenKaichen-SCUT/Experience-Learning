"""One real path per game and arm. A is evaluated separately from archived data."""
import os
import time
from common6 import *
from review_action import request as review_request,decide
from native_adapter import witness,canon_function,step_function
def event(path,x):
    with path.open("ab") as f:f.write(pack(x)+b"\n");f.flush();os.fsync(f.fileno())
class Journal:
    # Restore the current attempt if interrupted. A completed action is never re-sampled.
    def __init__(self,w,g,folder):
        self.w=w;self.g=g;self.folder=folder;self.live=False;self.prefix=[];self.pending=None
        self.physical=folder/"physical.jsonl"
        p=folder/"reset.json"
        if p.exists():self.initial=get(p)
        else:
            self.initial=w.reset(g);self.live=True;put(p,self.initial);event(self.physical,dict(kind="reset",purpose="start",hash=tag(self.initial)))
        assert self.initial["game_id"]==g["game_id"] and tag(self.initial)==g["reset_sha256"]
    def call(self,op,**kw):
        assert op=="step" and self.pending is not None
        number=len(self.prefix)+1;cmd=kw["command"];ready,due=self.pending;assert cmd==due
        p=self.folder/f"env-{number:02}.json"
        if p.exists():
            old=get(p);assert old["command"]==cmd and old["ready_sha256"]==ready;result=old["reply"]
        else:
            if not self.live:
                init=self.w.reset(self.g);assert init==self.initial;event(self.physical,dict(kind="reset",purpose="restore",hash=tag(init)))
                for i,(command,previous) in enumerate(self.prefix,1):
                    replay=self.w.call("step",command=command);assert replay==previous
                    event(self.physical,dict(kind="restore_action",step=i,command=command,reply_sha256=tag(replay)))
                self.live=True
            result=self.w.call("step",command=cmd)
            put(p,dict(command=cmd,ready_sha256=ready,reply=result));event(self.physical,dict(kind="actual_action",step=number,command=cmd,ready_sha256=ready,reply_sha256=tag(result)))
        self.prefix.append((cmd,result));self.pending=None
        return result
def context(goal,opening,steps,reviews,thoughts,proposal):
    history=[dict(step=s["step"],thoughts=r["state"]["current_reasoning"],final_action=r["decision"]["final_action"],actual_dispatched=s["dispatched"],visible_feedback=s["actor_feedback"]) for s,r in zip(steps,reviews,strict=True)]
    return dict(current_task=goal,initial_visible_observation=opening,executed_history=history,current_visible_state=history[-1]["visible_feedback"] if history else opening,
        current_reasoning=thoughts,proposed_action=proposal,remaining_environment_steps=20-len(history))
def one(worker,g,arm,sig,rules,model,memory,stepfn,canon):
    from branch4 import CheckedActor,NativeLimit,World
    from expel_paths import game_task
    import upstream as off
    t=g["task_id"];folder=WORK/"live"/arm/t;folder.mkdir(parents=True,exist_ok=True)
    tic=time.perf_counter();j=Journal(worker,g,folder);initial=j.initial;opening,sep,goal=game_task(initial).rpartition("\n\n");assert sep
    steps=[];reviews=[]
    class ReviewActor(CheckedActor):
        def review_before_dispatch(self,proposal,message_type):
            assert not self.env.terminated and not self.env.is_truncated() and len(steps)==len(reviews)==self.curr_step-1
            calls=[c for c in self.calls if c["step"]==self.curr_step];thoughts=[c["parsed_message"] for c in calls if c["parsed_type"]=="thought"]
            state=context(goal,opening,steps,reviews,thoughts,proposal)
            p=folder/f"ready-{self.curr_step:02}.json";old=get(p) if p.exists() else None
            if arm=="C":
                if old:
                    search=old["retrieval"];assert search["query"]==__import__("decision_memory").question(state)
                    hist=[memory.bank[h["experience_id"]] for h in search["hits"]]
                else:hist,search=memory.retrieve(state)
            else:hist,search=[],None
            rq=review_request(state,self.rules,list(self.fewshots),hist)
            if old:
                call=old["call"];assert call["request"]==rq
            else:call=structured_call(model,folder/"reviews"/f"step-{self.curr_step:02}",rq)
            ids=[e["experience_id"] for e in hist];d=decide(call,proposal,ids,self.llm_parser,self.curr_step);final=d["final_action"]
            if message_type=="action":
                if d["replace"]:
                    msg,typ,other=self.llm_parser("> "+final,self.curr_step,False);assert typ=="action" and other["action"]==final
                    self.prompt_history[-1]=msg
            else:
                assert message_type=="thought" and proposal=="N/A" and len(calls)==3
                # Native fallback staged no action message. Record the final command alongside the three real thoughts.
                msg=off.scope["HumanMessage"](content="> "+final);self.prompt_history.append(msg)
            expected,actual=canon(final);_,would=canon(proposal)
            ready=dict(t=t,arm=arm,step=self.curr_step,state=state,proposal_message_type=message_type,base_call_hashes=[tag(c["request"]) for c in calls],retrieval=search,
              retrieved_ids=ids,call=call,decision=d,proposed_dispatch_spelling=would,final_official_action=expected,final_dispatch_spelling=actual,
              changed_action=would!=actual,staged_last_message=self.prompt_history[-1].content)
            locked(p,ready);assert j.pending is None;j.pending=(tag(ready),actual);reviews.append(ready);return final
    actor=ReviewActor(World(j),folder/"actor",g,initial,"E2",rules,[]);actor.replaying=False;actor.native=None;actor.refusals=[]
    why=None
    while not(actor.env.terminated or actor.env.is_truncated() or (steps and steps[-1]["environment"]["done"])):
        at=len(actor.calls);n=actor.curr_step;prev=actor.env.last_action
        try:stepfn(actor)
        except NativeLimit:why="native_context_exhausted";break
        s=dict(step=n,**actor.env.last_receipt,model_call_indices=list(range(at+1,len(actor.calls)+1)),actor_feedback=actor.last_display,repeated_official_action=prev==actor.env.last_action)
        assert len(reviews)==n and j.pending is None and s["dispatched"]==reviews[-1]["final_dispatch_spelling"] and s["official_action"]==reviews[-1]["final_official_action"]
        steps.append(s)
    won=(steps[-1]["environment"] if steps else initial)["won"];assert won==actor.env.reward
    if why is None:why="environment_won" if won else "repeated_action" if steps and steps[-1]["repeated_official_action"] else "max_steps" if len(steps)==20 else "environment_done"
    return dict(t=t,arm=arm,game_id=g["game_id"],freeze=sig,initial=initial,static_demonstrations=list(actor.fewshots),P1=actor.rules,trajectory=steps,reviews=reviews,
        actor_calls=actor.calls,actor_refusals=actor.refusals,native_capacity_receipt=actor.native,success=bool(won),termination_reason=why,
        actor_cost=costs(actor.calls,actor.refusals),review_cost=total(usage(r["call"]) for r in reviews),physical_events=jl(j.physical),
        seconds=time.perf_counter()-tic)
def execute(arm):
    from access6 import guard
    guard(arm)
    from decision_memory import Memory
    import world4
    model=runtime();world4.WORK=WORK
    frozen=get(OUT/"formal_freeze.json");assert all(fh(HERE/k)==v for k,v in frozen["code"].items())
    w=witness();assert w==get(OUT/"native_adapter_witness.json");stepfn=step_function(w);canon=canon_function(w)
    assert fh(ONE/"final_rules_p1.json")==frozen["rules"] and fh(OUT/"pilot_manifest.json")==frozen["test"]
    if arm=="C":assert fh(OUT/"decision_index.json.gz")==frozen["index"] and fh(OUT/"decision_experience_bank.jsonl")==frozen["bank"]
    memory=Memory() if arm=="C" else None;rules=get(ONE/"final_rules_p1.json")["rules"];sig=tag(frozen)
    games=get(OUT/"pilot_manifest.json")["selected"];assert len(games)==32 and len({g["split"] for g in games})==1
    with model.serving():
        assert get(OUT/"model_runtime.json")==frozen["runtime_config"]
        with world4.worker(games[0]["split"],"expel6-"+arm) as worker:
            for i,g in enumerate(games,1):
                p=OUT/"episodes"/arm/(g["task_id"]+".json.gz")
                if not p.exists():gz(p,one(worker,g,arm,sig,rules,model,memory,stepfn,canon))
                ep=ungz(p);assert ep["freeze"]==sig and ep["t"]==g["task_id"] and ep["arm"]==arm
                print("completed",arm,i,"/ 32",g["task_id"],"real decisions",len(ep["trajectory"]),flush=True)
if __name__=="__main__":execute(sys.argv[1])
