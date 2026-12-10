"""Record immutable points in the experiment, with files required to match the release."""
from common10 import *
def main():
    x=[dict(stage="base",commit=BASE,unchanged_files=[])]
    logs=git("log","--format=%H%x09%s",BASE+"..HEAD").splitlines()
    def add(stage,subject,files):
        hits=[r.split("\t")[0] for r in logs if r.split("\t",1)[1]==subject];assert len(hits)==1,(stage,hits)
        x.append(dict(stage=stage,commit=hits[0],unchanged_files=["experiments/expel_10/"+f for f in files]))
    add("milestones_and_design","Seal ExpeL-7 and ExpeL-9 sources and preregister ExpeL-10 gates",["design.json","outputs/checkpoint_manifest.json"])
    add("selection_and_algorithms","Freeze online regression, controlled states, study gates and arbitration algorithm",["online_predictor.py","joint_policy.py","train_arbiter.py","outputs/controlled_state_manifest.json","outputs/prospective_pool.json","outputs/predictor_regression.json"])
    add("arbiter_before_outcomes","Seal learned arbitration, all sixteen advance choices and the controlled evaluator",["outputs/arbitration_parameters.npz","outputs/controlled_predictions.jsonl","outputs/controlled_execution_freeze.json","evaluate_controlled.py"])
    add("preregistered_formal_methods","Preregister common candidate generation and conditional new-game evaluation",["candidate_generator.py","evaluate_agent.py","analyze_formal.py"])
    add("closed_controlled_execution","Seal all 64 actual controlled branches before paired outcome analysis",["outputs/controlled_raw_seal.json"])
    add("final_new_identities_before_unblinding","Seal unseen games, original reset receipts and split provenance before evidence unblinding",["outputs/new_game_manifest.json","outputs/new_resets.json.gz"])
    add("controlled_evaluation","Evaluate controlled outcomes and apply the preregistered progression gate",["outputs/controlled_comparison.csv","outputs/controlled_summary.json"])
    add("formal_freeze","Seal the formal evaluation configuration and gate status",["outputs/formal_evaluation_freeze.json"])
    locked(OUT/"stage_commits.json",x)
if __name__=="__main__":main()

