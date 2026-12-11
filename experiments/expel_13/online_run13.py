"""Independent real paths, read-only experience, and receipt-checked deterministic base transport."""
from common13 import *
from continuation_policy import visible, ended, reason
from execution_journal import Journal
from actor_adapter import stage
from online_joint import Risk13, Retriever, decide

class ReadyJournal(Journal):
    expected = None
    def call(self, op, **arguments):
        if self.arm != "A":
            path, digest = self.expected
            assert fh(path)==digest and get(path)["final_dispatched_action"]==arguments["command"]
        reply=super().call(op,**arguments)
        self.expected=None
        return reply

def one(worker, game, arm, freeze, model, risk, retriever, step_function, canon):
    from branch4 import CheckedActor, NativeLimit, request, perform, World
    import upstream as upstream
    t=game["task_id"]
    folder=WORK/"formal"/arm/t
    start=time.perf_counter()
    steps=[]; decisions=[]; transport=[]
    journal=ReadyJournal(worker,game,folder)
    journal.arm=arm
    initial=journal.reset(game)
    assert tag(initial)==game["reset_sha256"] and initial["game_id"]==game["game_id"]

    class LoggedActor(CheckedActor):
        def prompt_agent(self):
            body=request(self)
            signature=tag(body)
            index=len(self.calls)+1
            logical=dict(arm=arm,t=t,step=self.curr_step,index=index)
            old_folder=self.folder
            self.folder=WORK/"base_transport"/t/freeze["runtime_hash"]/signature
            location=self.folder/f"call-{index:03}"
            owner=location/"first_logical_caller.json"
            req=location/"request.json"
            if req.exists():assert get(req)==body
            if not owner.exists():put(owner,dict(**logical,request_sha256=signature))
            source=get(owner)
            assert source["request_sha256"]==signature
            try:
                return super().prompt_agent()
            finally:
                self.folder=old_folder
                if req.exists():assert get(req)==body
                transport.append(dict(**logical,request_sha256=signature,first_caller=source,
                                      receipt_key=tag([t,freeze["runtime_hash"],signature,index])))

        def review_before_dispatch(self,proposal,kind):
            n=self.curr_step
            assert arm!="A" and len(steps)==n-1
            before=visible(initial,steps)
            original_dispatch=canon(proposal)[1]
            current=[c for c in self.calls if c["step"]==n]
            thoughts=[c["parsed_message"] for c in current if c["parsed_type"]=="thought"]
            req_ids=[tag(c["request"]) for c in current]
            staged=upstream.wire(self.prompt_history)
            path=folder/f"ready-{n:02}.json"
            if path.exists():
                row=get(path)
                assert (row["visible_state_before"],row["original_action"],row["base_request_hashes"],row["original_staged_history_sha256"])==(before,proposal,req_ids,tag(staged))
            else:
                result=decide(arm,model,folder/"candidate"/f"step-{n:02}",static,before,proposal,thoughts,risk,retriever,self.llm_parser,canon)
                assert upstream.wire(self.prompt_history)==staged
                row=dict(t=t,arm=arm,game_id=game["game_id"],decision_step=n,visible_state_before=before,
                         original_action=proposal,proposal_kind=kind,base_request_hashes=req_ids,original_staged_history_sha256=tag(staged),
                         risk_model_sha256=PARAM_SHA,feature_version=risk.version,original_input_sha256=tag([before,original_dispatch]),
                         alternative_input_sha256=tag([before,result["alternative_dispatched_action"]]) if result["alternative_risk"] is not None else None,**result)
            final=stage(self,proposal,kind,row,canon)
            final_official,final_dispatch=canon(final)
            assert final_dispatch==row["final_dispatched_action"]
            if not row["replacement_accepted"]:assert upstream.wire(self.prompt_history)==staged and final==proposal
            row.update(final_staged_history_sha256=tag(upstream.wire(self.prompt_history)),final_official_action=final_official)
            locked(path,row)
            digest=fh(path)
            journal.expected=(path,digest)
            decisions.append(dict(**row,ready_file_sha256=digest))
            return final

    actor=LoggedActor(World(journal),folder/"unused",game,initial,"E2",get(E[1]/"final_rules_p1.json")["rules"],[])
    actor.replaying=False;actor.refusals=[];actor.native=None
    static=request(actor)["messages"][0]["content"]
    while not ended(actor,steps):
        try:
            if arm=="A":
                step=perform(actor)
            else:
                n=actor.curr_step
                previous=actor.env.last_action
                first=len(actor.calls)
                step_function(actor)
                step=dict(step=n,**actor.env.last_receipt,model_call_indices=list(range(first+1,len(actor.calls)+1)),
                          actor_feedback=actor.last_display,repeated_official_action=previous==actor.env.last_action)
                assert step["dispatched"]==decisions[-1]["final_dispatched_action"]
        except NativeLimit:
            break
        steps.append(step)
    won=bool((steps[-1]["environment"] if steps else initial)["won"])
    assert won==bool(actor.env.reward) and len(steps)<=20
    assert len(decisions)==(0 if arm=="A" else len(steps))
    return dict(t=t,arm=arm,game_id=game["game_id"],opening_sha256=game["opening_sha256"],split=game["split"],freeze=tag(freeze),
                initial=initial,first_base_prompt=static,trajectory=steps,decisions=decisions,base_calls=actor.calls,refused_requests=actor.refusals,
                native_capacity_receipt=actor.native,transport=transport,physical=lines(journal.log),success=won,
                termination_reason=reason(actor,steps,actor.native is not None),wall_seconds=time.perf_counter()-start)

def collect():
    freeze=check_stage("formal_evaluation_freeze")
    cohort=games()
    if not cohort:
        put(OUT/"no_formal_games.json",dict(reason="strict_identity_and_visible_opening_exhaustion",registered=0,dispatched=0,model_calls=0))
        if not (WORK/"collection_runs.jsonl").exists():append(WORK/"collection_runs.jsonl",dict(seconds=0.))
        return
    model=runtime()
    from world4 import worker
    from native_adapter import witness, step_function, canon_function
    from threadpoolctl import threadpool_limits
    wit=get(E[6]/"native_adapter_witness.json")
    assert witness()==wit
    native=step_function(wit)
    canon=canon_function(wit)
    start=time.perf_counter()
    with threadpool_limits(4),model.serving():
        assert fh(OUT/"model_runtime.json")==freeze["runtime_hash"]
        for split in ("valid_train","train"):
            selected=[g for g in cohort if g["split"]==split]
            if not selected:continue
            with worker(split,"expel13-"+split) as world:
                for arm in ARMS:
                    risk=Risk13(arm+"_online") if arm!="A" else None
                    retrieval=Retriever(risk.bank) if arm=="C" else None
                    for g in selected:
                        path=episode_path(g["task_id"],arm)
                        if not path.exists():zipped(path,one(world,g,arm,freeze,model,risk,retrieval,native,canon))
                        ep=unz(path)
                        assert ep["arm"]==arm and ep["freeze"]==tag(freeze) and ep["game_id"]==g["game_id"]
                        print("Sealed real path",arm,g["task_id"],flush=True)
    append(WORK/"collection_runs.jsonl",dict(seconds=time.perf_counter()-start))

def seal():
    paths=[episode_path(g["task_id"],arm) for g in games() for arm in ARMS]
    assert set(paths)==set((OUT/"episodes").glob("*/*.gz"))
    jl(OUT/"collection_runs.jsonl",lines(WORK/"collection_runs.jsonl"))
    locked(OUT/"outcome_freeze.json",dict(files=files(paths),count=len(paths),formal_freeze=fh(OUT/"formal_evaluation_freeze.json")))

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:seal()
    else:collect()
