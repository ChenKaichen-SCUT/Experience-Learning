"""Stage entry points for the registered 13B experiment. The native runner and decision rule are inherited."""
import argparse
from common13b import *

STAGES=("checkpoint","reselect-from-archived-screening","verify-cohort","regression","freeze","execute","seal","score-A","analyze","source-audit","release","verify")
NATIVE=("regression","execute","score-A")

def execute():
    from online_run13 import collect
    if (OUT/"outcome_freeze.json").exists():
        assert check_stage("outcome_freeze")["count"]==96
        return
    frozen=OUT/"formal_evaluation_freeze.json"
    assert git("rev-parse","HEAD:"+rel(frozen))==git("hash-object",str(frozen)) and check_stage("formal_evaluation_freeze")["registered_paths"]==96
    start=time.perf_counter()
    try:
        collect()
    finally:
        append(WORK/"attempt_times.jsonl",dict(seconds=time.perf_counter()-start))

def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=STAGES,default="verify",nargs="?");p.add_argument("--native-worker",action="store_true");args=p.parse_args()
    action=args.stage
    if action in NATIVE and not args.native_worker:
        exe=ROOT/".local/fd2/env/Scripts/python.exe"
        subprocess.run([str(exe),"-E","-u",str(STUDY/"run.py"),action,"--native-worker"],cwd=ROOT,check=True)
        return
    if action in NATIVE:sys.path.extend(envpaths())
    if action=="checkpoint":
        from checkpoint13b import checkpoint
        locked(OUT/"checkpoint_manifest.json",checkpoint())
    elif action=="reselect-from-archived-screening":
        from reselect13b import prepare
        prepare()
    elif action=="verify-cohort":
        from verify_cohort13b import verify
        print("Verified cohort",verify()["selected"])
    elif action in ("regression","freeze"):
        import setup13b
        getattr(setup13b,action)()
    elif action=="execute":execute()
    elif action=="seal":
        from online_run13 import seal
        seal()
        assert check_stage("outcome_freeze")["count"]==96
        jl(OUT/"attempt_times.jsonl",lines(WORK/"attempt_times.jsonl"))
    elif action=="score-A":
        if (OUT/"diagnostic_freeze.json").exists():check_stage("diagnostic_freeze")
        else:
            from score_a13 import main as score
            score()
    elif action=="analyze":
        from analysis13b import analyze
        analyze()
    elif action=="source-audit":
        from source_audit13 import compute
        print("Verified historical choices",compute(record=True)["unique_retrieved_choices"])
    elif action=="release":
        from release13b import create
        create()
    elif action=="verify":
        from verify13b import verify
        verify()

if __name__=="__main__":main()
