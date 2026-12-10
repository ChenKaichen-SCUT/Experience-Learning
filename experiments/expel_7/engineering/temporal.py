"""All facts are copied from the log. The forecast API has no after/terminal/inference arguments."""
def opening(reset):
    s=reset["observation"].removeprefix("-= Welcome to TextWorld, ALFRED! =-\n\n").strip();init,sep,task=s.rpartition("\n\n")
    assert sep and init and task
    return task,init
def before(task,init,history):
    return dict(task=task,initial_observation=init,executed_history=list(history),latest_observation=history[-1]["visible_observation"] if history else init)
def input_only(b,action):
    assert set(b)=={"task","initial_observation","executed_history","latest_observation"} and set(action)=={"dispatched_command"}
    assert all(set(h)=={"step","dispatched_command","visible_observation"} and h["step"]==n for n,h in enumerate(b["executed_history"],1))
    return dict(before=b,action=action)
def facts(ep):
    task,init=opening(ep["initial"]);history=[]
    for n,s in enumerate(ep["trajectory"],1):
        assert s["step"]==n
        env=s["environment"];cmd=s["dispatched"];visible=s["actor_feedback"]
        assert isinstance(cmd,str) and cmd.strip() and isinstance(visible,str) and isinstance(env["observation"],str) and all(isinstance(env[k],bool) for k in ("won","done"))
        yield dict(**input_only(before(task,init,history),dict(dispatched_command=cmd)),
            after=dict(visible_observation=visible,raw_environment_observation=env["observation"],won=env["won"],done=env["done"]),
            terminal=dict(episode_success=bool(ep["success"])),inference=None)
        history.append(dict(step=n,dispatched_command=cmd,visible_observation=visible))
def feedback_label(after):
    # Only the feedback adapter knows the environment's explicit no-effect response.
    return int(after["raw_environment_observation"].strip()=="Nothing happens.")
def prefix_index(f):return dict(before=f["before"],candidate_action=f["action"])
