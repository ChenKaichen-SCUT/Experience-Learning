"""Stage entry points. Archive verification never starts an environment or model server."""
import argparse
from common11 import *
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["checkpoint","regression","test","freeze","execute","seal-results","score-A","analyze","verify"]);p.add_argument("--full",action="store_true");p.add_argument("--native",default=str(ROOT/".local/fd2/env/Scripts/python.exe"));a=p.parse_args()
    cmds={"checkpoint":["checkpoint.py"],"regression":["regression.py"],"test":["protocol_tests.py"],"freeze":["formal_freeze.py"],"execute":["evaluate_agent.py"],"seal-results":["evaluate_agent.py seal"],
        "score-A":["diagnose_A.py"],"analyze":["analyze_results.py","costs.py","casebook.py","figure.py"],"verify":["verify.py"+(" --full" if a.full else "")]}
    for c in cmds[a.stage]:
        n,*args=c.split();exe=a.native if a.stage in ("test","execute","score-A") else sys.executable
        subprocess.run([exe,"-E","-u",str(HERE/n),*args],cwd=ROOT,check=True)
if __name__=="__main__":main()
