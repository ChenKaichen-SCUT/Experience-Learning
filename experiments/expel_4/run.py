"""Public stage entry points. Stage programs have separate processes and explicit dependencies."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

def main():
    here=Path(__file__).resolve().parent
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["verify","census","local","learning-plan","learn","cohort","witness","retrieval","encode-learning","diagnose","freeze","prefix","encode-test","predict","execute","analyze","report"])
    p.add_argument("--full-stats",action="store_true")
    a=p.parse_args()
    seq={"verify":[["verify.py",*(["--full-stats"] if a.full_stats else [])]],"census":[["analyze_transfer_commonality.py"]],"local":[["local_feedback_selection.py"],["report4.py"]],
        "learning-plan":[["prepare_decision_states.py"]],"learn":[["collect_state_feedback.py"]],"cohort":[["independent4.py"]],"witness":[["cohort_witness.py"]],
        "retrieval":[["retrieval4.py"]],"encode-learning":[["state_context_encoder.py","learning"]],"diagnose":[["diagnose_states.py"]],
        "freeze":[["evaluate_dynamic.py","freeze"]],"prefix":[["evaluate_dynamic.py","prefix"]],"encode-test":[["state_context_encoder.py","test"]],
        "predict":[["evaluate_dynamic.py","predict"]],"execute":[["evaluate_dynamic.py","execute"]],"analyze":[["analyze_results.py"]],
        "report":[["report4.py"],["failure_evidence.py"],["figure4.py"],["failure_report.py"],["final_report.py"]]}
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",PYTHONUTF8="1")
    if a.stage=="verify":
        for key in ("EXPEL1_RUN_DIR","EXPEL2_RUN_DIR","EXPEL3_OUT","EXPEL3_WORK"):env.pop(key,None)
    for n,*args in seq[a.stage]:
        subprocess.run([sys.executable,*(["-E"] if a.stage=="verify" else []),"-u",str(here/n),*args],cwd=here.parents[1],env=env,check=True)

if __name__=="__main__":main()
