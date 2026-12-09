"""Execute native ReAct steps; restore prefix actions using frozen responses and byte-check receipts."""
import time

from shared4 import ONE,OUT,WORK,add_event,content,costs,fh,get,tag
from evaluate import Actor,World
from capacity import confirmed_boundary
import upstream as off
import model

class PrefixMismatch(Exception): pass
class NativeLimit(Exception): pass

def match(a,b,field):
    if a!=b: raise PrefixMismatch(f"{field}: {tag(a)} != {tag(b)}")

def request(actor):
    msgs=off.wire(actor.collapse_prompts(actor.prompt_history))
    return dict(model=model.ALIAS,messages=msgs,stream=False,temperature=0,top_k=1,top_p=1,min_p=0,repeat_penalty=1,
        seed=42,cache_prompt=bool(actor.calls),max_tokens=-1,chat_template_kwargs={"enable_thinking":False},stop=["\n","\n\n"])

class CheckedActor(Actor):
    def prompt_agent(self):
        req=request(self)
        if self.replaying:
            at=len(self.calls)
            if at>=len(self.stored): raise PrefixMismatch("Missing recorded prefix response")
            c=self.stored[at]
            match(req,c["request"],"prefix HTTP request")
            match(self.curr_step,c["step"],"prefix actor step")
            self.prompt_history=self.collapse_prompts(self.prompt_history)
            self.calls.append(c)
            return c["response"]["choices"][0]["message"]["content"].strip("\n").strip().replace("\n","")
        path=self.folder/f"call-{len(self.calls)+1:03}"
        prior=next((p for p in sorted(path.glob("error-*.json")) if confirmed_boundary(get(p))),None)
        if not prior:
            try:
                return super().prompt_agent()
            except (RuntimeError,ValueError):
                prior=next((p for p in sorted(path.glob("error-*.json")) if confirmed_boundary(get(p))),None)
                if not prior: raise
        err=get(prior)
        match(req,get(path/"request.json"),"terminal HTTP request")
        match(tag(req),err["request_sha256"],"terminal receipt")
        self.native=err
        if err["response"] is None:
            self.refusals.append(dict(step=self.curr_step,request=req,receipt=err))
        else:
            self.calls.append(dict(step=self.curr_step,request=req,response=err["response"],seconds=err["seconds"],
                parsed_type="native_context_exhausted",parsed_message=None))
        raise NativeLimit()

def perform(actor):
    env=actor.env;i=len(actor.calls);n=actor.curr_step;previous=env.last_action
    off.react.step(actor)
    return dict(step=n,**env.last_receipt,model_call_indices=list(range(i+1,len(actor.calls)+1)),actor_feedback=actor.last_display,
                repeated_official_action=previous==env.last_action)

def plainstep(s): return {k:v for k,v in s.items() if k!="environment_seconds"}

def run(w,g,reset_hash,ids,phase,label,freeze,*,rules=True,prefix=None,history=None,only_prefix=False,verify_only=False):
    t=g["task_id"];folder=WORK/"calls"/phase/t/label
    tic=time.perf_counter()
    initial=w.reset(g)
    add_event(phase,kind="reset",target=t,condition=label)
    match(tag(initial),reset_hash,"reset");match(initial["game_id"],g["game_id"],"game ID")
    contents=content()
    rs=get(ONE/"final_rules_p1.json")["rules"]
    static=[f"static/{g['task_type']}/{i}" for i in range(2)]
    arm="E0" if not rules else "E2" if ids==static else "E3"
    actor=CheckedActor(World(w),folder,g,initial,arm,rs,[contents[h] for h in ids])
    actor.replaying=prefix is not None;actor.refusals=[];actor.native=None;actor.stored=(prefix or {}).get("model_calls",[])
    steps=[]
    before_req=None
    after_req=None
    proof=None
    if prefix is not None:
        match(ids,static,"prefix uses static examples");match(prefix["initial"],initial,"recorded reset")
        for old in prefix["trajectory"]:
            step=perform(actor)
            add_event(phase,kind="replay_action",target=t,condition=label,step=step["step"],receipt_sha256=tag(step["environment"]))
            match(plainstep(step),plainstep(old),"environment receipt, parser and actor feedback")
            steps.append(old)
        match(len(actor.calls),len(prefix["model_calls"]),"prefix call count")
        live=len(steps)==3 and not(actor.env.terminated or actor.env.is_truncated() or steps[-1]["environment"]["done"])
        before_req=request(actor) if live else None
        match(before_req,prefix["next_static_request"],"complete next static HTTP request")
        original=before_req
        if history:
            assert live and len(steps)==3 and ids[1]==static[1]
            old=contents[static[0]];new=contents[history]
            actor.prompt_history=actor.collapse_prompts(actor.prompt_history)
            # All elements after the original demonstration are kept byte for byte.
            first=actor.prompt_history[0]
            assert first.content.count(old)==1
            first.content=first.content.replace(old,new,1)
            actor.fewshots=[new,contents[static[1]]]
            after_req=request(actor)
            expected=dict(original,messages=[dict(m) for m in original["messages"]])
            expected["messages"][0]["content"]=expected["messages"][0]["content"].replace(old,new,1)
            match(after_req,expected,"single demonstration substitution")
            ids=[history,static[1]]
        elif live:
            after_req=request(actor);match(original,after_req,"static continuation")
        proof=dict(ok=True,game_id=g["game_id"],reset_sha256=tag(initial),prefix_sha256=tag(prefix),actions=[s["dispatched"] for s in steps],
            actual_environment_sha256=[tag(s["environment"]) for s in steps],prefix_request_sha256=[tag(c["request"]) for c in actor.calls],
            reached=live,used_steps=len(steps),remaining=20-len(steps),actor_next_step=actor.curr_step,env_next_step=actor.env.curr_step,
            actor_terminated=bool(actor.env.terminated),world_done=bool(steps and steps[-1]["environment"]["done"]),
            last_action=actor.env.last_action,static_request_sha256=tag(original) if live else None,
            branch_request_sha256=tag(after_req) if live else None,substitution=history)
        if verify_only: return proof,None
        assert live
    actor.replaying=False
    start_step=len(steps);start_calls=len(actor.calls);why=None
    while not(actor.env.terminated or actor.env.is_truncated() or (steps and steps[-1]["environment"]["done"])):
        try: step=perform(actor)
        except NativeLimit:
            why="native_context_exhausted";break
        steps.append(step)
        if only_prefix and len(steps)==3:
            if not(actor.env.terminated or actor.env.is_truncated() or step["environment"]["done"]): why="decision_boundary"
            break
    last=steps[-1]["environment"] if steps else initial
    won=bool(last["won"])
    if why is None:
        why="environment_won" if won else "repeated_action" if steps and steps[-1]["repeated_official_action"] else "max_steps" if len(steps)==20 else "environment_done"
    if prefix is not None and (actor.calls[start_calls:] or actor.refusals):
        actual=(actor.calls[start_calls:] or actor.refusals)[0]["request"]
        match(after_req,actual,"first actual continuation HTTP request")
    result=dict(task_id=t,game_id=g["game_id"],condition=label,freeze_id=freeze,initial=initial,
        start_step=start_step,prefix_calls=start_calls,selected_ids=ids,used_rules=rules,success=won,termination_reason=why,
        env_steps=len(steps),new_env_steps=len(steps)-start_step,calls=len(actor.calls),trajectory=steps,model_calls=actor.calls,
        refused_requests=actor.refusals,native_capacity_receipt=actor.native,new_cost=costs(actor.calls[start_calls:],actor.refusals),
        path_cost=costs(actor.calls,actor.refusals),seconds=time.perf_counter()-tic,
        next_static_request=request(actor) if why=="decision_boundary" else None)
    return proof,result
