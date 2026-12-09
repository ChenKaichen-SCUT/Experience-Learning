"""Extract the real static prefix; assign exploration independent of any branch outcome."""
from collections import Counter
import random
from shared4 import HERE,OUT,THREE,fh,fix,get,gz,historical,seed,tag,ungz

def summarize(row,v,ref):
    steps=row["trajectory"][:3]
    calls=row["model_calls"]
    n=sum(len(s["model_call_indices"]) for s in steps)
    pre=calls[:n]
    assert [i for s in steps for i in s["model_call_indices"]]==list(range(1,n+1))
    last=steps[-1] if steps else None
    live=len(steps)==3 and not (last["environment"]["won"] or last["environment"]["done"] or last["repeated_official_action"])
    pending=(calls[n:] or row.get("refused_requests",[]))
    nextreq=row.get("next_static_request") or (pending[0]["request"] if pending else None)
    if live: assert nextreq is not None
    why="decision_boundary" if live else row["termination_reason"]
    core=dict(initial=row["initial"],trajectory=steps,model_calls=pre,next_static_request=nextreq if live else None,
                source_ref=ref,game_id=row["game_id"],task_id=row["task_id"])
    state=dict(t=row["task_id"],game_id=row["game_id"],decision_step=3,steps_done=len(steps),remaining_steps=20-len(steps),
        reached=live,reason=why,initial_context=v["description"],initial_visible_observation=row["initial"]["observation"],
        executed_actions=[s["official_action"] for s in steps],dispatched=[s["dispatched"] for s in steps],
        visible_environment_feedback=[s["actor_feedback"] for s in steps],latest_visible_observation=(steps[-1]["actor_feedback"] if steps else row["initial"]["observation"]),
        native_visible_observations=[s["environment"]["observation"] for s in steps],visible_key=v["visible_sha256"],
        candidate_contents=[x["content"] for x in v["candidates"]],companion=v["static"][1],companion_hash=v["static_hashes"][1],
        source_ref=ref,prefix_sha256=tag(core),next_static_request_sha256=tag(nextreq) if live else None,
        actor_prompt_history=nextreq["messages"] if live else None)
    return state,core


def prepare():
    counts=Counter(); states={};assignments={}
    for t,g,v,row,ref in historical():
        st,pr=summarize(row,v,ref)
        p=OUT/"learning_prefixes"/(t+".json.gz");gz(p,pr)
        st["prefix_file"]=p.relative_to(OUT).as_posix()
        states[t]=st
        hs=st["candidate_contents"]
        if st["reached"] and hs:
            keys=[(h,1,st["companion_hash"]) for h in hs]
            low=min(counts[k] for k in keys)
            choices=sorted(k for k in keys if counts[k]==low)
            choose=random.Random(seed(42,"explore",g["game_id"])).choice(choices)
            assignments[t]=dict(content=choose[0],probability=1/len(choices),tied=[k[0] for k in choices],
                counts_before={k[0]:counts[k] for k in keys},order=len(assignments)+1)
            counts[choose]+=1
    assert list(states)==sorted(states)
    fix(OUT/"decision_state_manifest.json",dict(states=states,exploration=assignments,source="E2-P1 static trajectory; decision after third action",
        source_dataset_sha256=fh(THREE/"visible_tasks.json"),design=fh(HERE/"design.json")))
    print("Learning games",len(states),"live",sum(s["reached"] for s in states.values()),"eligible live explorations",len(assignments),flush=True)

if __name__=="__main__": prepare()
