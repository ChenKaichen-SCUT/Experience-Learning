"""Collect one real matched continuation per eligible learning game; checkpoint by game."""
from collections import Counter
from shared4 import HERE,ONE,OUT,ROOT,THREE,TWO,WORK,configure,dumpjl,fh,fix,get,gz,historical,jl,put,tag,ungz
from world4 import worker
from branch4 import PrefixMismatch,run
from measure4 import category

FILES=("shared4.py","world4.py","branch4.py","prepare_decision_states.py","collect_state_feedback.py","dynamic_selector.py","design.json")
def seal():
    return dict(code={n:fh(HERE/n) for n in FILES},data={n:fh(OUT/n) for n in ("decision_state_manifest.json","independent_test_manifest.json","local_prediction_freeze.json")},
        rule_sha256=fh(ONE/"final_rules_p1.json"),runtime_sha256=fh(TWO/"model_runtime.json"))

def collect():
    bundle=get(OUT/"decision_state_manifest.json");cfg=seal();fix(OUT/"collection_freeze.json",cfg);sig=tag(cfg)
    src={t:(g,v,r,ref) for t,g,v,r,ref in historical()}
    checks=[];feedback=[]
    model=configure()
    with model.serving():
        assert get(OUT/"model_runtime.json")==get(TWO/"model_runtime.json")
        for cohort,split in (("U","valid_unseen"),("V","valid_seen")):
            with worker(split,"collection-"+cohort) as w:
                ids=sorted(t for t in src if t.startswith(cohort))
                for i,t in enumerate(ids,1):
                    g,v,base,ref=src[t];st=bundle["states"][t];assignment=bundle["exploration"].get(t)
                    dest=WORK/"learning_results"/(t+".json")
                    if not dest.exists():
                        core=ungz(OUT/st["prefix_file"]);assert tag(core)==st["prefix_sha256"]
                        h=assignment["content"] if assignment else None
                        try:
                            proof,ep=run(w,g,tag(base["initial"]),v["static"],"collection",h or "control-audit",sig,
                                prefix=core,history=h,verify_only=not h)
                        except PrefixMismatch as exc:
                            proof=dict(ok=False,error=str(exc),game_id=g["game_id"],prefix_sha256=st["prefix_sha256"])
                            ep=None
                        f=None
                        if ep:
                            p=OUT/"state_episodes"/(t+".json.gz");gz(p,ep)
                            f=dict(id="S-"+t,t=t,cohort=cohort,game_id=g["game_id"],decision_state=t,state_sha256=st["prefix_sha256"],
                                h=h,slot=1,companion_id=st["companion"],comp=st["companion_hash"],control_outcome=int(base["success"]),
                                intervention_outcome=int(ep["success"]),state_delta=int(ep["success"])-int(base["success"]),label=category(base["success"],ep["success"]),
                                control_episode_ref=ref,intervention_episode_ref=dict(file=p.relative_to(OUT).as_posix(),episode_sha256=tag(ep)),
                                exploration=assignment,prefix_verification_sha256=tag(proof),new_cost=ep["new_cost"],new_env_steps=ep["new_env_steps"])
                        put(dest,dict(target=t,freeze=sig,proof=proof,feedback=f))
                    item=get(dest);assert item["freeze"]==sig
                    checks.append(dict(target=t,**item["proof"]))
                    if item["feedback"]: feedback.append(item["feedback"])
                    print(f"collection {cohort} {i}/{len(ids)} {t} feedback={len(feedback)} ok={item['proof']['ok']}",flush=True)
    dumpjl(OUT/"prefix_verification.jsonl",checks);dumpjl(OUT/"state_feedback.jsonl",feedback)
    events=jl(WORK/"collection_events.jsonl");dumpjl(OUT/"collection_events.jsonl",events)
    usage={k:sum(f["new_cost"][k] for f in feedback) for k in ("responses","requests","input_tokens","output_tokens","refused_input_tokens")}
    put(OUT/"state_feedback_collection_cost.json",dict(game_states=len(checks),valid_feedback=len(feedback),invalid_prefix=sum(not r["ok"] for r in checks),
        planned=len(bundle["exploration"]),new_complete_attempts=0,continuations=len(feedback),real_environment_resets=sum(e["kind"]=="reset" for e in events),
        actual_replayed_actions=sum(e["kind"]=="replay_action" for e in events),new_branch_actions=sum(f["new_env_steps"] for f in feedback),
        branch_cost=usage,per_valid_feedback={k:x/len(feedback) for k,x in usage.items()} if feedback else {},categories=dict(Counter(f["label"] for f in feedback))))
    print("State collection complete",len(feedback),flush=True)

if __name__=="__main__": collect()
