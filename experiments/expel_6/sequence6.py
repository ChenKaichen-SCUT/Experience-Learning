"""Wait for the real learning run, freeze memory/index/policy, then execute each arm in isolation."""
import argparse
import os
import subprocess
import time
from common6 import *
from freeze6 import FILES
def main():
    p=argparse.ArgumentParser();p.add_argument("--runtime",type=Path,required=True);p.add_argument("--record-freeze",action="store_true");a=p.parse_args()
    actor=str(a.runtime.resolve());env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    def run(exe,n,*args):
        print("RUN",n,*args,flush=True);subprocess.run([exe,"-u",str(HERE/n),*args],cwd=ROOT,env=env,check=True)
    while not (OUT/"bank_freeze.json").exists():time.sleep(5)
    if not (OUT/"native_adapter_witness.json").exists():run(actor,"native_adapter.py")
    if not (OUT/"decision_index.json.gz").exists():run(actor,"decision_memory.py")
    run(sys.executable,"freeze6.py")
    if a.record_freeze:
        seal=WORK/"formal_commit.txt"
        ns=[HERE/f for f in FILES]+[OUT/f for f in ("decision_learning_trace.jsonl","decision_experience_bank.jsonl","bank_freeze.json","native_adapter_witness.json","decision_index.json.gz","model_runtime.json","formal_freeze.json")]
        files=[p.relative_to(ROOT).as_posix() for p in ns]
        if seal.exists():subprocess.run(["git","diff","--quiet",seal.read_text().strip(),"--",*files],cwd=ROOT,check=True)
        else:
            subprocess.run(["git","add","--",*files],cwd=ROOT,check=True);subprocess.run(["git","commit","--quiet","--only","-m","Freeze ExpeL-6 learned decision bank, index and single-dispatch reviewer before pilot execution","--",*files],cwd=ROOT,check=True)
            rev=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip();seal.write_text(rev+"\n");print("SEALED",rev,flush=True)
    for arm in ("B","C"):
        if not all((OUT/"episodes"/arm/(g["task_id"]+".json.gz")).exists() for g in get(OUT/"pilot_manifest.json")["selected"]):run(actor,"evaluate_decisions.py",arm)
    print("ALL 64 REGISTERED PATHS COMPLETE",flush=True)
if __name__=="__main__":main()
