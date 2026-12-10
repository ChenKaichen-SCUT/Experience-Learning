"""One real reset and one path per game/arm. Store the complete intervention before dispatch."""
from common11 import *
from continuation_policy import visible,ended,reason
from execution_journal import Journal
from risk_intervention import choose
from actor_adapter import stage
from alternative import generate
class ReadyJournal(Journal):
    def call(self,op,**kw):
        if self.group=="B":
            assert self.expected is not None
            filename,sig,cmd=self.expected;assert get(filename)["final_dispatched_action"]==cmd==kw["command"] and fh(filename)==sig
        result=super().call(op,**kw);self.expected=None
        return result
def one(worker,g,arm,frozen,model,risk,stepfn,canon):
    from branch4 import CheckedActor,NativeLimit,request,perform,World
    import upstream as off
    t=g["task_id"];folder=WORK/"formal"/arm/t;tic=time.perf_counter();steps=[];reviews=[];transport=[]
    j=ReadyJournal(worker,g,folder);j.group=arm;j.expected=None
    initial=j.reset(g);assert tag(initial)==g["reset_sha256"] and initial["game_id"]==g["game_id"]
    class Logged(CheckedActor):
        def prompt_agent(self):
            rq=request(self);sig=tag(rq);n=len(self.calls)+1;ix=dict(arm=arm,t=t,step=self.curr_step,index=n)
            old=self.folder;self.folder=WORK/"base_transport"/t/frozen["runtime_hash"]/sig
            loc=self.folder/f"call-{n:03}";owner=loc/"first_logical_caller.json";rp=loc/"request.json"
            if rp.exists():assert get(rp)==rq
            if not owner.exists():put(owner,dict(**ix,request_sha256=sig))
            src=get(owner);assert src["request_sha256"]==sig
            try:return super().prompt_agent()
            finally:
                self.folder=old
                if rp.exists():assert get(rp)==rq
                transport.append(dict(**ix,request_sha256=sig,first_caller=src,shared=src["arm"]!=arm,receipt_key=tag([t,sig,n])))
        def review_before_dispatch(self,proposal,kind):
            assert arm=="B" and risk is not None and len(steps)==self.curr_step-1
            b=visible(initial,steps);od=canon(proposal)[1];n=self.curr_step;calls=[c for c in self.calls if c["step"]==n]
            thoughts=[c["parsed_message"] for c in calls if c["parsed_type"]=="thought"];p=folder/f"ready-{n:02}.json"
            staged=off.wire(self.prompt_history);signature=tag(staged);base_ids=[tag(c["request"]) for c in calls]
            if p.exists():
                row=get(p);assert (row["visible_state_before"],row["original_action"],row["base_request_hashes"],row["original_staged_history_sha256"])==(b,proposal,base_ids,signature)
            else:
                res=choose(b,od,risk.predict,lambda:generate(model,folder/"candidate"/f"step-{n:02}",static,b,proposal,thoughts,self.llm_parser,canon,n))
                assert off.wire(self.prompt_history)==staged
                row=dict(game_id=g["game_id"],t=t,decision_step=n,visible_state_before=b,original_action=proposal,proposal_kind=kind,
                    base_request_hashes=base_ids,original_staged_history_sha256=signature,risk_model_sha256=RISK_SHA,feature_version=risk.version,
                    original_input_sha256=tag([b,od]),alternative_input_sha256=tag([b,res["alternative_dispatched_action"]]) if res["alternative_risk"] is not None else None,**res)
            final=stage(self,proposal,kind,row,canon);assert canon(final)[1]==row["final_dispatched_action"]
            after=tag(off.wire(self.prompt_history))
            if not row["replacement_accepted"]:assert signature==after and final==proposal
            row["final_staged_history_sha256"]=after;row["final_official_action"]=canon(final)[0];locked(p,row)
            sig=fh(p);j.expected=p,sig,row["final_dispatched_action"];reviews.append(dict(**row,ready_file_sha256=sig));return final
    actor=Logged(World(j),folder/"unused",g,initial,"E2",get(E[1]/"final_rules_p1.json")["rules"],[])
    actor.replaying=False;actor.refusals=[];actor.native=None;static=request(actor)["messages"][0]["content"]
    while not ended(actor,steps):
        try:
            if arm=="A":s=perform(actor)
            else:
                n=actor.curr_step;prev=actor.env.last_action;at=len(actor.calls);stepfn(actor)
                s=dict(step=n,**actor.env.last_receipt,model_call_indices=list(range(at+1,len(actor.calls)+1)),actor_feedback=actor.last_display,repeated_official_action=prev==actor.env.last_action)
                assert (s["dispatched"],s["official_action"])==(reviews[-1]["final_dispatched_action"],reviews[-1]["final_official_action"])
        except NativeLimit:break
        steps.append(s)
    won=bool((steps[-1]["environment"] if steps else initial)["won"])
    assert won==bool(actor.env.reward) and len(steps)<=20 and (not reviews if arm=="A" else len(reviews)==len(steps))
    return dict(t=t,game_id=g["game_id"],opening_sha256=g["opening_sha256"],split=g["split"],arm=arm,freeze=tag(frozen),initial=initial,
        first_base_prompt=static,trajectory=steps,decisions=reviews,base_calls=actor.calls,refused_requests=actor.refusals,native_capacity_receipt=actor.native,
        transport=transport,physical=lines(j.log),success=won,termination_reason=reason(actor,steps,actor.native is not None),wall_seconds=time.perf_counter()-tic)
def run():
    model=runtime()
    from native_adapter import witness,step_function,canon_function
    from world4 import worker
    from threadpoolctl import threadpool_limits
    from risk_predictor import Risk
    f=get(OUT/"formal_evaluation_freeze.json");assert all(fh(ROOT/k)==h for k,h in f["files"].items())
    wit=get(E[6]/"native_adapter_witness.json");assert wit==witness();stepfn=step_function(wit);canon=canon_function(wit)
    games=get(OUT/"new_game_manifest.json")["games"];risk=None;start=time.perf_counter()
    with threadpool_limits(4),model.serving():
        assert fh(OUT/"model_runtime.json")==f["runtime_hash"]
        for split in ("valid_train","train"):
            with worker(split,"expel11-"+split) as w:
                for arm in "AB":
                    for g in (g for g in games if g["split"]==split):
                        p=OUT/"episodes"/arm/(g["task_id"]+".json.gz")
                        if not p.exists():
                            if arm=="B" and risk is None:risk=Risk("B_online")
                            zipped(p,one(w,g,arm,f,model,risk if arm=="B" else None,stepfn,canon))
                        ep=unz(p);assert ep["freeze"]==tag(f) and ep["game_id"]==g["game_id"]
                        print("Sealed real path",arm,g["task_id"],flush=True)
    append(WORK/"collection_runs.jsonl",dict(seconds=time.perf_counter()-start))
def seal():
    ps=sorted((OUT/"episodes").glob("*/*.gz"));assert len(ps)==64
    locked(OUT/"outcome_freeze.json",dict(files={rel(p):fh(p) for p in ps},count=64,formal_freeze=fh(OUT/"formal_evaluation_freeze.json")))
if __name__=="__main__":(seal if sys.argv[1:]==["seal"] else run)()
