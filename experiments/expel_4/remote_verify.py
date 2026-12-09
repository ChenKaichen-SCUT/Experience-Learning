"""Verify a published version in a fresh remote-only checkout, including earlier freeze objects."""
import argparse
from datetime import datetime,timezone
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from shared4 import ROOT,WORK,get,put,sha

REMOTE="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--commit",default="HEAD");p.add_argument("--proxy")
    p.add_argument("--parent",type=Path,default=WORK);p.add_argument("--full-stats",action="store_true");a=p.parse_args()
    cmd=["git",*(["-c","http.https://github.com.proxy="+a.proxy] if a.proxy else [])]
    def git(*parts,cwd=ROOT):return subprocess.check_output([*cmd,*parts],cwd=cwd).decode("utf8").strip()
    commit=git("rev-parse","--verify",a.commit+"^{commit}");assert re.fullmatch("[0-9a-f]{40}",commit)
    a.parent.mkdir(exist_ok=True,parents=True);base=Path(tempfile.mkdtemp(prefix="remote-verify-"+commit[:10]+"-",dir=a.parent));clone=base/"checkout"
    git("clone","--quiet","--depth","12","--filter=blob:none","--no-checkout","--single-branch","--branch","main",REMOTE,str(clone))
    if git("rev-parse","HEAD",cwd=clone)!=commit:git("fetch","--quiet","--depth","12","origin",commit,cwd=clone)
    git("sparse-checkout","set",*["experiments/expel_"+str(i) for i in range(5)],"protocol/alf1",cwd=clone)
    git("checkout","--quiet","--detach",commit,cwd=clone)
    assert git("rev-parse","HEAD",cwd=clone)==commit and git("remote","get-url","origin",cwd=clone)==REMOTE
    stages=get(clone/"experiments/expel_4/outputs/publication_stages.json")
    for stage in stages:
        rev=stage["commit"]
        if subprocess.call([*cmd,"cat-file","-e",rev+"^{commit}"],cwd=clone,stderr=subprocess.DEVNULL):
            git("fetch","--quiet","--depth","1","origin",rev,cwd=clone)
        for f in stage["files"]:
            assert git("rev-parse",rev+":"+f,cwd=clone)==git("rev-parse","HEAD:"+f,cwd=clone)
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    for k in ("EXPEL4_WORK","EXPEL4_OUT","EXPEL3_WORK","EXPEL3_OUT","EXPEL1_RUN_DIR","EXPEL2_RUN_DIR"):env.pop(k,None)
    args=[sys.executable,"-E","-u","experiments/expel_4/run.py","verify",*(["--full-stats"] if a.full_stats else [])]
    proc=subprocess.run(args,cwd=clone,env=env,capture_output=True);log=(proc.stdout+proc.stderr).decode("utf8",errors="replace");print(log,flush=True);proc.check_returncode()
    assert git("status","--porcelain",cwd=clone)==""
    remote_main=git("ls-remote",REMOTE,"refs/heads/main").split()[0]
    put(base/"verification.json",dict(remote=REMOTE,commit=commit,remote_main=remote_main,git_status="clean",checkout=str(clone),
        stages=stages,full_stats=a.full_stats,checked_utc=datetime.now(timezone.utc).isoformat(),log=log,log_sha256=sha(log.encode())))
    print("Clean remote checkout",commit,"main",remote_main,flush=True);print(base/"verification.json",flush=True)
if __name__=="__main__":main()
