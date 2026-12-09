"""Public CLI; verification and analysis never run an environment or start an LLM."""
import argparse
import os
import subprocess
from common6 import *
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("prepare","learn","execute","analyze","verify","verify-embeddings","seal"));p.add_argument("--runtime",type=Path);p.add_argument("--full-stats",action="store_true");p.add_argument("--record-freeze",action="store_true")
    p.add_argument("--record-embedding-check",action="store_true")
    a=p.parse_args();actor=str(a.runtime.resolve()) if a.runtime else sys.executable
    def run(exe,n,*args):
        env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
        if a.stage in ("learn","execute","verify-embeddings"):
            native=[str(ROOT/q) for q in ("experiments/expel_4","experiments/expel_1","scripts",".local/fd2/extras",".local/fd6/deps",".local/expel0/deps")]
            env["PYTHONPATH"]=os.pathsep.join(native+([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        subprocess.run([exe,"-u",str(HERE/n),*args],cwd=ROOT,env=env,check=True)
    if a.stage=="prepare":
        run(sys.executable,"prepare_decision_contrasts.py");run(sys.executable,"prepare_pilot.py");run(sys.executable,"register6.py")
    if a.stage=="learn":run(actor,"learn_decision_experiences.py")
    if a.stage=="execute":run(sys.executable,"sequence6.py","--runtime",actor,*(["--record-freeze"] if a.record_freeze else []))
    if a.stage=="analyze":run(sys.executable,"analyze_results.py");run(sys.executable,"case_evidence.py");run(sys.executable,"audit_afterwards.py");run(sys.executable,"report6.py")
    if a.stage=="verify":run(sys.executable,"verify.py",*(["--full-stats"] if a.full_stats else []))
    if a.stage=="verify-embeddings":run(actor,"verify_embeddings.py",*(["--record"] if a.record_embedding_check else []))
    if a.stage=="seal":run(sys.executable,"verify.py","seal")
if __name__=="__main__":main()
