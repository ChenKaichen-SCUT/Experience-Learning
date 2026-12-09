"""Continue the real, current experiment across long native calls and durable phase boundaries."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[1]
WORK=ROOT/".local/expel4"
OUT=BASE/"outputs"
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--runtime",type=Path,required=True);ap.add_argument("--record-freezes",action="store_true")
    args=ap.parse_args();runtime=str(args.runtime.resolve())
    env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    def call(exe,script,*extra):
        cmd=[exe,"-u",str(BASE/script),*extra]
        print("RUN",script,*extra,flush=True);subprocess.run(cmd,cwd=ROOT,env=env,check=True)
    def commit(stage,files,msg):
        if not args.record_freezes:return
        path=WORK/(stage+"-commit.txt")
        if path.exists():
            rev=path.read_text().strip()
            for name in files:
                if (BASE/name).is_file():
                    rel=(BASE/name).relative_to(ROOT).as_posix()
                    subprocess.run(["git","diff","--quiet",rev,"--",rel],cwd=ROOT,check=True)
            return
        files=[(BASE/name).relative_to(ROOT).as_posix() for name in files]
        subprocess.run(["git","add","--",*files],cwd=ROOT,check=True)
        subprocess.run(["git","commit","--quiet","--only","-m",msg,"--",*files],cwd=ROOT,check=True)
        rev=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        path.write_text(rev+"\n");print("SEALED",stage,rev,flush=True)
    while not (OUT/"state_feedback_collection_cost.json").exists():time.sleep(12)
    if not (OUT/"formal_freeze.json").exists():
        call(sys.executable,"diagnose_states.py")
        call(runtime,"evaluate_dynamic.py","freeze")
    scripts=["state_context_encoder.py","matching4.py","dynamic_selector.py","branch4.py","prepare_decision_states.py","diagnose_states.py",
             "independent4.py","retrieval4.py","evaluate_dynamic.py","cohort_witness.py","sequence4.py","resolved_config.yaml"]
    names=["state_feedback.jsonl","state_episodes","prefix_verification.jsonl","collection_freeze.json","collection_events.jsonl","state_feedback_collection_cost.json",
           "model_runtime.json","learning_encoding.json","learning_vectors.f32.gz","learning_geometry.json.gz","test_visible_catalog.json",
           "independent_cohort_witness.json.gz","environment_audit.json","state_diagnostics.json","state_diagnostic_freeze.json","state_diagnostic_predictions","formal_freeze.json"]
    commit("formal",scripts+["outputs/"+p for p in names],"Freeze real state feedback and all ExpeL-4 formal algorithms before test inference")
    if not (OUT/"test_decision_states.json").exists():call(runtime,"evaluate_dynamic.py","prefix")
    if not (OUT/"test_encoding.json").exists():call(runtime,"state_context_encoder.py","test")
    if not (OUT/"formal_execution_plan.json").exists():call(runtime,"evaluate_dynamic.py","predict")
    names=["test_decision_states.json","test_prefixes","test_encoding.json","test_geometry.json.gz","test_vectors.f32.gz","dynamic_selection_predictions.jsonl",
           "formal_selector_bundle.json.gz","formal_selection_timing.json","formal_execution_plan.json","matched_random_mask.json"]
    commit("choices",["outputs/"+p for p in names],"Seal ExpeL-4 third-step choices and rate-matched random mask before formal continuations")
    if not (OUT/"dynamic_evaluation_episodes.jsonl").exists():call(runtime,"evaluate_dynamic.py","execute")
    call(sys.executable,"analyze_results.py")
    print("FORMAL EXPERIMENT COMPLETE",flush=True)

if __name__=="__main__":main()
