"""Replay verified environment commands; rebuild neutral visible history without model replies."""
from common10 import *
from engineering.temporal import opening,before
def make_actor(w,g,initial,policy,folder):
    from branch4 import CheckedActor,World
    actor=CheckedActor(World(w),folder,g,initial,"E2" if policy=="pi1" else "E0",get(E[1]/"final_rules_p1.json")["rules"],[])
    actor.replaying=False;actor.refusals=[];actor.native=None
    return actor
def neutral_step(actor,official):
    import upstream as off
    prev=actor.env.last_action;n=actor.curr_step
    observed,actor.reward,actor.terminated,actor.truncated,_=actor.env.step(official)
    rec=actor.env.last_receipt
    if official=="N/A":observed="You are thinking too many times without taking action."
    msg=off.scope["HumanMessage"](content="> "+rec["dispatched"])
    feedback,method=actor.observation_formatter(observed,step=n);assert method=="append"
    actor.prompt_history.extend([msg,feedback]);actor.print_message(feedback);off.base.after_step(actor)
    actor.prompt_history=actor.collapse_prompts(actor.prompt_history);actor.curr_step+=1
    return dict(step=n,**rec,model_call_indices=[],actor_feedback=actor.last_display,repeated_official_action=prev==actor.env.last_action)
def visible(initial,steps):
    task,room=opening(initial)
    return before(task,room,[dict(step=s["step"],dispatched_command=s["dispatched"],visible_observation=s["actor_feedback"]) for s in steps])
def ended(actor,steps):return actor.env.terminated or actor.env.is_truncated() or bool(steps and steps[-1]["environment"]["done"])
def reason(actor,steps,native):
    return ("environment_won" if actor.env.reward else "native_context_exhausted" if native else "repeated_action" if steps and steps[-1]["repeated_official_action"] else "max_steps" if actor.env.is_truncated() else "environment_done")
class Mismatch(ValueError):pass
def check(a,b,field):
    if a!=b:raise Mismatch(f"{field}: {tag(a)} != {tag(b)}")
def restore(w,g,spec,policy,folder,record):
    from branch4 import request
    initial=w.reset(g);record(dict(kind="reset",sha256=tag(initial)))
    check(tag(initial),g["reset_sha256"],"reset");check(initial["game_id"],g["game_id"],"identity")
    actor=make_actor(w,g,initial,policy,folder);steps=[];prefix_hash=tag([g["game_id"],tag(initial)])
    for old in spec["prefix"]:
        check(bool(ended(actor,steps)),False,"premature stop")
        r=neutral_step(actor,old["official_action"]);steps.append(r)
        record(dict(kind="prefix_action",step=r["step"],command=r["dispatched"],receipt_sha256=tag(r["environment"])))
        for k in ("step","official_action","dispatched","actor_feedback","repeated_official_action","environment"):check(r[k],old[k],k)
        prefix_hash=tag([prefix_hash,r["dispatched"],r["actor_feedback"],tag(r["environment"])])
    b=visible(initial,steps);check(prefix_hash,spec["verified_prefix_hash"],"receipt chain");check(b,spec["before"],"visible state")
    check(tag([g["game_id"],tag(initial),tag([g["game_id"],tag(initial),b]),prefix_hash]),spec["parent"],"state identity")
    check(actor.curr_step,actor.env.curr_step,"step counter");check(actor.curr_step,len(steps)+1,"decision step");check(bool(ended(actor,steps)),False,"live decision")
    proof=dict(t=g["task_id"],game_id=g["game_id"],parent=spec["parent"],pair_id=spec["pair_id"],policy=policy,reset_sha256=tag(initial),verified_prefix_hash=prefix_hash,
        receipts=[tag(r["environment"]) for r in steps],visible_state_sha256=tag(b),used=len(steps),remaining=20-len(steps),last_official_action=actor.env.last_action,
        actor_next=actor.curr_step,env_next=actor.env.curr_step,before_request_sha256=tag(request(actor)),historical_Qwen_calls=0)
    return actor,initial,steps,proof

