"""Explicit stages. Do not rerun sealed deterministic conditions to increase the sample size."""
import argparse
from common10 import *
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["checkpoint","regression","prospective","new-games","select","train","freeze-controlled","controlled","analyze-controlled","freeze-formal","formal","analyze-formal","costs","verify"]);p.add_argument("--full",action="store_true");p.add_argument("--native",default=str(ROOT/".local/fd2/env/Scripts/python.exe"));a=p.parse_args()
    cmd={"checkpoint":"checkpoint.py","regression":"regression.py","prospective":"prospective_pool.py","new-games":"prepare_new_games.py","select":"select_controlled_states.py","train":"train_arbiter.py","freeze-controlled":"controlled_branch.py freeze","controlled":"controlled_branch.py","analyze-controlled":"evaluate_controlled.py","freeze-formal":"evaluate_agent.py freeze","formal":"evaluate_agent.py","analyze-formal":"analyze_formal.py","costs":"costs.py","verify":"verify.py"}[a.stage].split()
    if a.stage=="verify" and a.full:cmd.append("--full")
    exe=a.native if a.stage in ("new-games","select","controlled","formal") else sys.executable
    subprocess.run([exe,"-E","-u",str(HERE/cmd[0]),*cmd[1:]],cwd=ROOT,check=True)
if __name__=="__main__":main()

