"""Fetch the exact release from GitHub, independently of the working repository and its caches."""
import argparse
from datetime import datetime,timezone
import re
import subprocess
import tempfile
from common6 import *
REMOTE="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def main():
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");p.add_argument("--full-stats",action="store_true");a=p.parse_args()
    git=["git",*(["-c","http.https://github.com.proxy="+a.proxy] if a.proxy else [])]
    def g(*args,cwd=ROOT):return subprocess.check_output([*git,*args],cwd=cwd).decode().strip()
    rev=g("rev-parse",a.commit+"^{commit}");assert re.fullmatch("[a-f0-9]{40}",rev)
    WORK.mkdir(parents=True,exist_ok=True);path=Path(tempfile.mkdtemp(prefix="remote-"+rev[:10]+"-",dir=WORK));clone=path/"checkout"
    g("clone","--quiet","--branch","main","--single-branch","--depth","16","--filter=blob:none","--no-checkout",REMOTE,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=rev:g("fetch","--quiet","--depth","16","origin",rev,cwd=clone)
    g("sparse-checkout","set",*["experiments/expel_"+str(i) for i in range(7)],"protocol/alf1",cwd=clone)
    g("checkout","--quiet","--detach",rev,cwd=clone);assert g("rev-parse","HEAD",cwd=clone)==rev and g("remote","get-url","origin",cwd=clone)==REMOTE
    for d in ("expel_4","expel_5","expel_6"):
        for s in get(clone/"experiments"/d/"outputs/publication_stages.json"):
            c=s["commit"]
            if subprocess.call([*git,"cat-file","-e",c+"^{commit}"],cwd=clone,stderr=subprocess.DEVNULL):g("fetch","--quiet","--depth","1","origin",c,cwd=clone)
            for f in s["files"]:assert g("rev-parse",c+":"+f,cwd=clone)==g("rev-parse",rev+":"+f,cwd=clone),f
    env=dict(os.environ,OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",PYTHONUTF8="1")
    for k in list(env):
        if k.startswith("EXPEL") and k.endswith(("_OUT","_WORK","_RUN_DIR")):env.pop(k)
    run=subprocess.run([sys.executable,"-E","-u","experiments/expel_6/verify.py",*(["--full-stats"] if a.full_stats else [])],cwd=clone,env=env,capture_output=True)
    log=(run.stdout+run.stderr).decode("utf8",errors="replace");print(log,flush=True);run.check_returncode();assert not g("status","--porcelain",cwd=clone)
    tip=g("ls-remote",REMOTE,"refs/heads/main").split()[0]
    put(path/"verification.json",dict(remote=REMOTE,commit=rev,remote_main=tip,git_status="clean",full_stats=a.full_stats,checkout=str(clone),checked_utc=datetime.now(timezone.utc).isoformat(),log=log,log_sha256=sha(log.encode())))
    print("Verified fresh GitHub checkout",rev,"remote main",tip,flush=True);print(path/"verification.json",flush=True)
if __name__=="__main__":main()
