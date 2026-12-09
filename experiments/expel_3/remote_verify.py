"""Clone only from GitHub, inspect the freeze ancestry, and replay the exact remote release."""
import argparse
from datetime import datetime,timezone
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from io3 import ROOT,WORK,put,sha

REMOTE="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
DESIGN="19f47bc76cd105dfde6eaee6fe008804f7c935f6"
PREDICTIONS="5905ff9704341b5ee9b125c134cfd40231e64f84"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit",default="HEAD")
    p.add_argument("--proxy")
    p.add_argument("--parent",type=Path,default=WORK)
    p.add_argument("--full-stats",action="store_true")
    args=p.parse_args()
    cmd=["git",*(["-c","http.https://github.com.proxy="+args.proxy] if args.proxy else [])]
    def git(*parts,cwd=ROOT):
        return subprocess.check_output([*cmd,*parts],cwd=cwd).decode("utf8").strip()
    commit=git("rev-parse","--verify",args.commit+"^{commit}")
    assert re.fullmatch("[0-9a-f]{40}",commit)
    args.parent.mkdir(parents=True,exist_ok=True)
    parent=Path(tempfile.mkdtemp(prefix="remote-verify-"+commit[:10]+"-",dir=args.parent))
    clone=parent/"checkout"
    git("clone","--quiet","--filter=blob:none","--no-checkout","--single-branch","--branch","main","--depth","4",REMOTE,str(clone))
    if git("rev-parse","HEAD",cwd=clone)!=commit:
        git("fetch","--quiet","--depth","4","origin",commit,cwd=clone)
    git("sparse-checkout","set","experiments/expel_0","experiments/expel_1","experiments/expel_2","experiments/expel_3","protocol/alf1",cwd=clone)
    git("checkout","--quiet","--detach",commit,cwd=clone)
    assert git("rev-parse","HEAD",cwd=clone)==commit and git("remote","get-url","origin",cwd=clone)==REMOTE
    # Older releases may lie outside the current shallow main history.
    for rev in (DESIGN,PREDICTIONS):
        if subprocess.call([*cmd,"cat-file","-e",rev+"^{commit}"],cwd=clone,stderr=subprocess.DEVNULL):
            git("fetch","--quiet","--depth","2","origin",rev,cwd=clone)
    assert git("rev-parse",PREDICTIONS+"^",cwd=clone)==DESIGN
    for revision,name in ((DESIGN,"design_freeze.json"),(PREDICTIONS,"prediction_freeze.json")):
        path="experiments/expel_3/outputs/"+name
        assert git("rev-parse",revision+":"+path,cwd=clone)==git("rev-parse","HEAD:"+path,cwd=clone)
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    for k in ("EXPEL3_WORK","EXPEL3_OUT","EXPEL1_RUN_DIR","EXPEL2_RUN_DIR"):
        env.pop(k,None)
    command=[sys.executable,"-E","-u","experiments/expel_3/run.py","verify"]
    if args.full_stats:
        command.append("--full-stats")
    proc=subprocess.run(command,cwd=clone,env=env,capture_output=True)
    log=(proc.stdout+proc.stderr).decode("utf8",errors="replace")
    print(log,flush=True)
    proc.check_returncode()
    assert git("status","--porcelain",cwd=clone)==""
    remote_main=git("ls-remote",REMOTE,"refs/heads/main").split()[0]
    put(parent/"verification.json",dict(remote=REMOTE,commit=commit,remote_main=remote_main,checkout=str(clone),git_status="clean",
        checked_utc=datetime.now(timezone.utc).isoformat(),earlier_design=DESIGN,earlier_choices=PREDICTIONS,full_stats=args.full_stats,
        verification_log=log,log_sha256=sha(log.encode())))
    print("Clean remote checkout",commit,"main",remote_main,flush=True)
    print(parent/"verification.json",flush=True)


if __name__=="__main__":
    main()
