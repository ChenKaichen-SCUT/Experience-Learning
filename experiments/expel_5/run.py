"""Explicit stage entry points. Only the native actor stages need the frozen runtime dependencies."""
import argparse
import os
import subprocess
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("prepare","extract","plan","execute","analyze","report","verify"));p.add_argument("--batch",choices=("pilot","reserve"),default="pilot")
    p.add_argument("--full-stats",action="store_true");a=p.parse_args()
    files={"prepare":["prepare_pilot.py",a.batch],"extract":["extract_local_experience.py",a.batch],"plan":["evaluate_local.py","plan",a.batch],
        "execute":["evaluate_local.py","execute",a.batch],"analyze":["analyze_results.py",a.batch],"report":["report5.py"],"verify":["verify.py",*(["--full-stats"] if a.full_stats else [])]}
    script,*args=files[a.stage];env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    subprocess.run([sys.executable,*(["-E"] if a.stage=="verify" else []),"-u",str(HERE/script),*args],cwd=HERE.parents[1],env=env,check=True)
if __name__=="__main__":main()
