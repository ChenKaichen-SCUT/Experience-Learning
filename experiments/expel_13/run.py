"""Use the pinned native libraries for collection. Verification runs entirely offline."""
import argparse
import runpy
from common13 import *

STAGES={
    "checkpoint":"checkpoint13.py","screen":"cohort13.py","regression":"regression13.py",
    "freeze":"freeze13.py","execute":"online_run13.py","seal":"online_run13.py",
    "score-A":"score_a13.py","analyze":"analyze13.py","verify":"verify13.py"}
NATIVE={"screen","regression","execute","score-A"}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=STAGES,default="verify",nargs="?")
    parser.add_argument("--native-worker",action="store_true")
    args=parser.parse_args()
    if args.stage=="execute" and (OUT/"outcome_freeze.json").exists():
        print("All formal paths are sealed.")
        return
    if args.stage in NATIVE and not args.native_worker:
        exe=ROOT/".local/fd2/env/Scripts/python.exe"
        subprocess.run([str(exe),"-E","-u",str(HERE/"run.py"),args.stage,"--native-worker"],check=True,cwd=ROOT)
        return
    if args.stage in NATIVE:sys.path.extend(envpaths())
    path=HERE/STAGES[args.stage]
    sys.argv=[str(path)]+(["seal"] if args.stage=="seal" else [])
    runpy.run_path(str(path),run_name="__main__")

if __name__=="__main__":main()
