from pathlib import Path
import copy,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common7 import *
from engineering.temporal import *
def run():
    episodes=steps=0;witnesses=[];es=[q for a in "BC" for q in sorted((E[6]/"episodes"/a).glob("*.json.gz"))]
    for p in es:
        ep=objgz(p);fs=list(facts(ep));episodes+=1;steps+=len(fs)
        for i,f in enumerate(fs):
            r=ep["reviews"][i];s=ep["trajectory"][i];ctx=r["state"];inp=prefix_index(f);b=inp["before"]
            assert b["task"]==ctx["current_task"] and b["initial_observation"]==ctx["initial_visible_observation"] and b["latest_observation"]==ctx["current_visible_state"]
            assert b["executed_history"]==[dict(step=j+1,dispatched_command=t["dispatched"],visible_observation=t["actor_feedback"]) for j,t in enumerate(ep["trajectory"][:i])]
            assert inp["candidate_action"]["dispatched_command"]==s["dispatched"] and f["after"]["raw_environment_observation"]==s["environment"]["observation"]
            # Mutate current and subsequent feedback, all later commands, and terminal label. The current input must not change.
            fake=dict(ep,success=not ep["success"],trajectory=[dict(q) for q in ep["trajectory"]])
            for j in range(i,len(fs)):
                q=fake["trajectory"][j];q.update(actor_feedback="AFTER_SENTINEL",environment=dict(q["environment"],observation="AFTER_SENTINEL",won=not q["environment"]["won"]))
                if j>i:q["dispatched"]="FUTURE_ACTION_SENTINEL"
            assert prefix_index(list(facts(fake))[i])==inp
        witnesses.append(dict(episode=ep["t"],arm=ep["arm"],steps=len(fs),input_chain=tag([prefix_index(x) for x in fs])))
    bank=lines(E[6]/"decision_experience_bank.jsonl");before_index=[]
    contrasts={c["contrast_id"]:c for c in lines(E[6]/"decision_contrast_catalog.jsonl")}
    for e in bank:
        c=contrasts[e["contrast_id"]];hist=[dict(step=s["step"],dispatched_command=s["action"],visible_observation=s["visible_observation"]) for s in c["shared_execution_history"]]
        document=dict(before=before(c["task_description"],c["initial_visible_observation"],hist),historical_candidate_commands=sorted(c[k]["first_different_action"] for k in ("branch_success","branch_failure")))
        before_index.append(dict(experience_id=e["experience_id"],facts_only_index=document,inference_separate_sha256=tag(e["inference"])))
    return dict(episodes=episodes,steps=steps,current_future_and_terminal_perturbations=steps,verified=True,witnesses=witnesses,legacy_before_index=before_index,legacy_index_used_in_predictor=False)
if __name__=="__main__":v=run();locked(OUT/"temporal_boundary_tests.json",v);print(v["episodes"],v["steps"])
