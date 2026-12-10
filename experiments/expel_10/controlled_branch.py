"""Two real branches per fixed game per policy. No reviews or simulated responses."""
from common10 import *
from execution_journal import Journal
from continuation_policy import neutral_step,restore,ended,reason,visible
from engineering.temporal import feedback_label
def collect():
    model=runtime()
    from branch4 import request,perform,NativeLimit
    from world4 import worker
    from online_predictor import predict_state_distance
    from threadpoolctl import threadpool_limits
    freeze=get(OUT/"controlled_execution_freeze.json");assert all(fh(ROOT/k)==h for k,h in freeze["files"].items())
    specs=unz(OUT/"controlled_prefix_packets.json.gz");ps={q["pair_id"]:q for q in lines(OUT/"controlled_predictions.jsonl")}
    games={g["game_id"]:g for g in get(E[4]/"independent_test_manifest.json")["games"]}
    start=time.perf_counter()
    with threadpool_limits(4),model.serving(),worker("valid_train","expel10-controlled") as w:
        assert get(OUT/"model_runtime.json")==get(E[4]/"model_runtime.json")
        for policy in ("pi1","pi2"):
            for i,s in enumerate(specs,1):
                for arm in ("E","P"):
                    dest=OUT/"controlled_raw"/policy/f"{s['t']}-{arm}.json.gz"
                    if dest.exists():
                        assert unz(dest)["freeze"]==tag(freeze);continue
                    tic=time.perf_counter();pre=ps[s["pair_id"]];g=games[s["game_id"]];folder=WORK/"live"/policy/(s["t"]+"-"+arm)
                    journal=Journal(w,g,folder);actor,initial,steps,proof=restore(journal,g,s,policy,folder/"qwen",lambda v:None)
                    n=len(steps);assert n==s["depth"] and len(actor.calls)==0
                    a=s["arms"][arm];before_req=request(actor)
                    score=pre["scores"][arm];assert score["dispatched_command"]==a["command"] and pre["before_sha256"]==tag(visible(initial,steps))
                    forced=neutral_step(actor,a["official_action"]);steps.append(forced)
                    assert forced["dispatched"]==score["dispatched_command"] and not actor.calls
                    post=visible(initial,steps)
                    snap=folder/"after_forced_before_continuation.json"
                    if not snap.exists():
                        at=time.perf_counter();d=predict_state_distance(post)
                        put(snap,dict(visible_state=post,D_hat=d,model=fh(MODELS[2]),receipt=tag(forced["environment"]),post_sha256=tag(post),continuation_calls_so_far=len(actor.calls),seconds=time.perf_counter()-at))
                    obs=get(snap);assert obs["visible_state"]==post and obs["continuation_calls_so_far"]==0
                    native=False
                    while not ended(actor,steps):
                        try:r=perform(actor)
                        except NativeLimit:native=True;break
                        steps.append(r)
                    won=bool((steps[-1]["environment"])["won"]);assert won==bool(actor.env.reward) and len(steps)<=20
                    ep=dict(t=s["t"],game_id=g["game_id"],parent=s["parent"],pair_id=s["pair_id"],policy=policy,arm=arm,freeze=tag(freeze),
                        initial=initial,prefix_verification=proof,before_forcing_request=before_req,prediction=score,
                        forced_index=n,after_forced=obs,trajectory=steps,model_calls=actor.calls,refused_requests=actor.refusals,
                        native_capacity_receipt=actor.native,physical=lines(journal.log),terminal_success=won,remaining_successful_path_length=len(steps)-n-1 if won else None,
                        actual_subsequent_steps=len(steps)-n-1,termination_reason=reason(actor,steps,native),actual_no_effect_label=feedback_label({"raw_environment_observation":forced["environment"]["observation"]}),seconds=time.perf_counter()-tic)
                    zipped(dest,ep)
                print("Finished conditions",policy,i,"/ 16",s["t"],flush=True)
    append(WORK/"collection_runs.jsonl",dict(seconds=time.perf_counter()-start))
def freeze():
    paths=[HERE/k for k in ("common10.py","design.json","online_predictor.py","select_controlled_states.py","continuation_policy.py","joint_policy.py","train_arbiter.py","execution_journal.py","controlled_branch.py","evaluate_controlled.py")]
    paths.extend(OUT/k for k in ("checkpoint_manifest.json","controlled_state_manifest.json","controlled_prefix_packets.json.gz","predictor_regression.json","prospective_pool.json","arbitration_dataset.jsonl.gz","arbitration_parameters.npz","arbitration_model_manifest.json","controlled_predictions.jsonl"))
    paths.extend([E[1]/"final_rules_p1.json",E[4]/"model_runtime.json",E[6]/"native_adapter_witness.json",*MODELS])
    locked(OUT/"controlled_execution_freeze.json",dict(files={rel(p):fh(p) for p in paths},policies=["pi1","pi2"],arms=["E","P"],actual_conditions_max=64,design=get(HERE/"design.json")["gate"]))
if __name__=="__main__":(freeze if sys.argv[1:]==["freeze"] else collect)()

