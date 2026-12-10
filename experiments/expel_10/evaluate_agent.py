"""Conditional formal evaluation. The native actor and alternative generator receive no outcome labels."""
from collections import Counter
from common10 import *
from continuation_policy import ended,reason,visible
from execution_journal import Journal
def freeze_formal():
    design=get(HERE/"design.json");gate=get(OUT/"controlled_summary.json")["gate"];manifest=get(OUT/"new_game_manifest.json");pool=get(OUT/"prospective_pool.json")
    assert len(manifest["games"])==manifest["count"] and all(g["game_id"] in pool["ordered"][g["split"]] for g in manifest["games"])
    assert pool["identity_screen"]==fh(HERE/"prepare_new_games.py")
    files=[HERE/k for k in ("evaluate_agent.py","candidate_generator.py","analyze_formal.py","online_predictor.py","joint_policy.py","execution_journal.py","continuation_policy.py","design.json")]
    files += [OUT/k for k in ("new_game_manifest.json","prospective_pool.json","new_resets.json.gz","controlled_summary.json","arbitration_parameters.npz","arbitration_model_manifest.json","controlled_execution_freeze.json")]
    locked(OUT/"formal_evaluation_freeze.json",dict(files={rel(p):fh(p) for p in files},protocol=design["formal"],gate=gate,eligible=gate["eligible_to_run_formal"] and manifest["count"]==32,new_games=manifest["count"],arms=["A","B","C"],steps=20))
def one(w,g,arm,model,pars,stepfn,canon,freeze):
    import upstream as off
    from branch4 import CheckedActor,perform,NativeLimit,request
    from evaluate import World
    from online_predictor import engine,predict_state_distance
    from joint_policy import decide
    from candidate_generator import generate
    t=g["task_id"];folder=WORK/"formal_live"/arm/t;j=Journal(w,g,folder);initial=j.reset(g);assert tag(initial)==g["reset_sha256"]
    trace=[];steps=[];post=[];base_shared=[];start=time.perf_counter()
    class ReviewActor(CheckedActor):
        def prompt_agent(self):
            rq=request(self);key=tag(rq);old=self.folder;self.folder=WORK/"formal_shared"/"base"/key
            loc=self.folder/f"call-{len(self.calls)+1:03}"
            base_shared.append(dict(request_id=key,cache_hit=(loc/"response.json").exists() or bool(list(loc.glob("error-*.json")))))
            try:return super().prompt_agent()
            finally:self.folder=old
        def review_before_dispatch(self,proposal,message_type):
            b=visible(initial,steps);n=self.curr_step
            thoughts=[c["parsed_message"] for c in self.calls if c["step"]==n and c["parsed_type"]=="thought"]
            alt=generate(model,WORK/"formal_shared"/"candidate",static,b,proposal,thoughts,self.llm_parser,canon,n)
            initial_dispatch=canon(proposal)[1];actions=[initial_dispatch];choice=0;scores=[];d=None;why=alt["reason"];tic=time.perf_counter()
            if alt["usable"]:actions.append(alt["dispatch"])
            try:
                scores=engine().candidates(b,actions)
                if len(actions)==2:
                    d=decide(scores,pars)
                    if arm=="B":
                        choice=int(scores[1]["p_no_effect"]<scores[0]["p_no_effect"]);why="minimum_risk"
                    else:choice=d["J"];why=d["reason"]
            except (ValueError,RuntimeError,ArithmeticError) as exc:why="predictor_technical_error";d=dict(error=repr(exc));choice=0
            final=proposal if choice==0 else alt["parsed"];official,dispatched=canon(final);assert dispatched==actions[choice]
            msg=off.scope["HumanMessage"](content="> "+dispatched)
            if message_type=="action":self.prompt_history[-1]=msg
            else:assert message_type=="thought" and proposal=="N/A";self.prompt_history.append(msg)
            trace.append(dict(step=n,before=b,original=proposal,original_dispatched=initial_dispatch,candidate=alt,scores=scores,decision=d,choice=choice,reason=why,
                final=final,official=official,dispatched=dispatched,base_call_ids=[tag(c["request"]) for c in self.calls if c["step"]==n],prediction_seconds=time.perf_counter()-tic))
            return final
    cls=CheckedActor if arm=="A" else ReviewActor
    actor=cls(World(j),folder/"base",g,initial,"E2",get(E[1]/"final_rules_p1.json")["rules"],[])
    actor.replaying=False;actor.refusals=[];actor.native=None;static=request(actor)["messages"][0]["content"]
    while not ended(actor,steps):
        b=visible(initial,steps);tic=time.perf_counter()
        try:
            if arm=="A":s=perform(actor)
            else:
                n=actor.curr_step;prev=actor.env.last_action;at=len(actor.calls);stepfn(actor)
                s=dict(step=n,**actor.env.last_receipt,model_call_indices=list(range(at+1,len(actor.calls)+1)),actor_feedback=actor.last_display,repeated_official_action=prev==actor.env.last_action)
                assert trace[-1]["dispatched"]==s["dispatched"] and trace[-1]["official"]==s["official_action"]
        except NativeLimit:break
        if arm=="A":
            # Passive risk logging on a copied, pre-action packet never changes a native action.
            pt=time.perf_counter();score=engine().candidates(b,[s["dispatched"]]);trace.append(dict(step=s["step"],before=b,original=s["official_action"],original_dispatched=s["dispatched"],candidate=None,
                scores=score,decision=None,choice=0,reason="native",dispatched=s["dispatched"],prediction_seconds=time.perf_counter()-pt))
        steps.append(s);st=visible(initial,steps);tic=time.perf_counter();path=folder/f"distance-{len(steps):02}.json"
        if not path.exists():put(path,dict(visible_state_sha256=tag(st),D_hat=predict_state_distance(st),seconds=time.perf_counter()-tic))
        observed=get(path);assert observed["visible_state_sha256"]==tag(st);post.append(observed)
    assert len(steps)==len(trace)==len(post)<=20
    return dict(t=t,game_id=g["game_id"],split=g["split"],arm=arm,freeze=tag(freeze),initial=initial,trajectory=steps,decisions=trace,after_states=post,base_calls=actor.calls,refusals=actor.refusals,base_cache=base_shared,actual_physical=lines(j.log),success=bool(steps and steps[-1]["environment"]["won"]),termination_reason=reason(actor,steps,actor.native is not None),seconds=time.perf_counter()-start)
def execute():
    fr=get(OUT/"formal_evaluation_freeze.json")
    if not fr["eligible"]:raise SystemExit("The registered gate did not admit new formal paths.")
    assert all(fh(ROOT/k)==v for k,v in fr["files"].items())
    model=runtime()
    from native_adapter import canon_function,step_function,witness
    from world4 import worker
    from threadpoolctl import threadpool_limits
    from online_predictor import read_npz
    w0=get(E[6]/"native_adapter_witness.json");assert witness()==w0
    canon=canon_function(w0);stepfn=step_function(w0);pars=read_npz(OUT/"arbitration_parameters.npz")
    games=get(OUT/"new_game_manifest.json")["games"]
    with threadpool_limits(4),model.serving():
        assert get(OUT/"model_runtime.json")==get(E[4]/"model_runtime.json")
        for arm in fr["arms"]:
            for split in ("valid_train","train"):
                gg=[g for g in games if g["split"]==split]
                if not gg:continue
                with worker(split,"expel10-formal-"+arm) as w:
                    for g in gg:
                        path=OUT/"formal_raw"/arm/(g["task_id"]+".json.gz")
                        if not path.exists():zipped(path,one(w,g,arm,model,pars,stepfn,canon,fr))
                        assert unz(path)["freeze"]==tag(fr);print("Completed",arm,g["task_id"],flush=True)
if __name__=="__main__":(freeze_formal if sys.argv[1:]==["freeze"] else execute)()

