"""Run the registered extraction, seal all choices in Git, then allow the real C continuations."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from common5 import HERE,ROOT,WORK,batch_dir,get,tag
def main():
    p=argparse.ArgumentParser();p.add_argument("batch",choices=("pilot","reserve"));p.add_argument("--runtime",type=Path,required=True);p.add_argument("--record-freeze",action="store_true");a=p.parse_args()
    b=a.batch;out=batch_dir(b);exe=str(a.runtime.resolve());env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    def call(e,s,*args):
        print("RUN",s,*args,flush=True);subprocess.run([e,"-u",str(HERE/s),*args],cwd=ROOT,env=env,check=True)
    assert (out/"extraction_requests.jsonl").is_file()
    if not (out/"extraction_freeze.json").exists():call(exe,"extract_local_experience.py",b)
    if not (out/"execution_plan.json").exists():call(sys.executable,"evaluate_local.py","plan",b)
    if a.record_freeze:
        files=[out/n for n in ("extraction_results.jsonl","local_experiences.jsonl","extraction_freeze.json","execution_plan.json","extraction_requests.jsonl")]
        files+=[HERE/"outputs/model_runtime.json"]
        args=[f.relative_to(ROOT).as_posix() for f in files]
        marker=WORK/(b+"-choices-commit.txt")
        if marker.exists():subprocess.run(["git","diff","--quiet",marker.read_text().strip(),"--",*args],cwd=ROOT,check=True)
        else:
            subprocess.run(["git","add","--",*args],cwd=ROOT,check=True)
            subprocess.run(["git","commit","--quiet","--only","-m","Freeze ExpeL-5 "+b+" excerpts and complete branch requests before continuation","--",*args],cwd=ROOT,check=True)
            rev=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip();marker.write_text(rev+"\n");print("SEALED",rev,flush=True)
    if not (out/"local_evaluation_episodes.jsonl").exists():call(exe,"evaluate_local.py","execute",b)
    print("ALL REGISTERED CONTINUATIONS FINISHED",b,flush=True)
if __name__=="__main__":main()
