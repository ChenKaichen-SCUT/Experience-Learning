"""Portable verification and optional offline reproduction into a separate output directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    here=Path(__file__).resolve().parent
    root=here.parents[1]
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    v=sub.add_parser("verify")
    v.add_argument("--full-stats",action="store_true")
    r=sub.add_parser("replay")
    r.add_argument("--run-dir",type=Path,required=True)
    r.add_argument("--reencode-python",type=Path,help="Optional Python environment with local frozen MPNet dependencies")
    args=parser.parse_args()
    if args.cmd=="verify":
        from verify import verify
        verify(args.full_stats)
        return
    run=args.run_dir.resolve()
    dest=run/"outputs"
    if dest==here/"outputs" or (here/"outputs") in dest.parents:
        raise ValueError("Choose a separate reproduction directory.")
    published=here/"outputs"
    dest.mkdir(exist_ok=True,parents=True)
    env=dict(os.environ,EXPEL3_OUT=str(dest),EXPEL3_WORK=str(run/"work"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",PYTHONUTF8="1")
    def step(script,*arguments,python=sys.executable,isolated_env=True):
        subprocess.run([str(python),*(["-E"] if isolated_env else []),"-u",str(here/script),*arguments],cwd=root,env=env,check=True)
    step("prepare_feedback.py")
    if args.reencode_python:
        step("embeddings.py",python=args.reencode_python.resolve(),isolated_env=False)
    else:
        for name in ("context_vectors.f32.gz","context_distances.json.gz","embedding_manifest.json"):
            shutil.copyfile(published/name,dest/name)
    step("split_feedback.py")
    step("predict.py","freeze")
    step("predict.py")
    step("analyze_results.py")
    step("figures3.py")
    step("report3.py")
    shutil.copyfile(published/"EXPEL_3_FAILURE_INVESTIGATION.md",dest/"EXPEL_3_FAILURE_INVESTIGATION.md")
    step("verify.py","seal")
    step("verify.py","--full-stats")


if __name__=="__main__":
    main()
