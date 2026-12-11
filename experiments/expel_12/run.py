"""Offline verification by default. Native collection is a separate explicit stage."""
import argparse
from common12 import *
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",nargs="?",default="verify",choices=["checkpoint","memory","diagnostics","preflight","freeze","generate","collect","analyze","verify"]);p.add_argument("--native",default=str(ROOT/".local/fd2/env/Scripts/python.exe"));a=p.parse_args()
    stages={"checkpoint":["checkpoint.py"],"memory":["build_action_memory.py","retrieve_action_evidence.py"],"diagnostics":["select_diagnostic_states.py"],"preflight":["native12.py controlled_candidate_branch.py preflight"],"freeze":["freeze12.py"],"generate":["native12.py generate_experience_candidate.py"],"collect":["native12.py controlled_candidate_branch.py"],"analyze":["evaluate_candidates.py","costs12.py"],"verify":["verify.py"]}
    if a.stage in ("generate","collect") and (OUT/("candidate_freeze.json" if a.stage=="generate" else "outcome_freeze.json")).exists():
        print("Already sealed. Use verify for offline recomputation.");return
    for s in stages[a.stage]:
        script,*args=s.split()
        subprocess.run([a.native if script=="native12.py" else sys.executable,"-E","-u",str(HERE/script),*args],cwd=ROOT,check=True)
if __name__=="__main__":main()
