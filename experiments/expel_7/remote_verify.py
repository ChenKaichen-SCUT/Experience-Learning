"""Fetch a fresh isolated GitHub checkout and verify actual released objects, data and fits."""
import argparse,re,subprocess,tempfile
from datetime import datetime,timezone
from common7 import *
REMOTE="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def main():
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");p.add_argument("--full",action="store_true");a=p.parse_args()
    git=["git",*(["-c","http.https://github.com.proxy="+a.proxy] if a.proxy else [])]
    def g(*args,cwd=ROOT):return subprocess.check_output([*git,*args],cwd=cwd).decode().strip()
    rev=g("rev-parse",a.commit+"^{commit}");assert re.fullmatch("[0-9a-f]{40}",rev)
    WORK.mkdir(parents=True,exist_ok=True);folder=Path(tempfile.mkdtemp(prefix="remote-"+rev[:10]+"-",dir=WORK));clone=folder/"checkout"
    g("clone","--quiet","--branch","main","--single-branch","--depth","12","--filter=blob:none","--no-checkout",REMOTE,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=rev:g("fetch","--quiet","--depth","12","origin",rev,cwd=clone)
    g("sparse-checkout","set",*["experiments/expel_"+str(i) for i in range(8)],"protocol/alf1",cwd=clone)
    g("checkout","--quiet","--detach",rev,cwd=clone);assert g("rev-parse","HEAD",cwd=clone)==rev and g("remote","get-url","origin",cwd=clone)==REMOTE
    stages=get(clone/"experiments/expel_7/outputs/publication_stages.json")
    def tree(k):return {s.split("\t",1)[1]:s.split("\t",1)[0].split()[-1] for s in g("ls-tree","-r",k,"--","experiments/expel_7",cwd=clone).splitlines()}
    final=tree(rev);parent=START
    for s in stages:
        c=s["commit"]
        if subprocess.call([*git,"cat-file","-e",c+"^{commit}"],cwd=clone,stderr=subprocess.DEVNULL):g("fetch","--quiet","--depth","2","origin",c,cwd=clone)
        assert g("rev-parse",c+"^",cwd=clone)==parent;old=tree(c);assert all(old[k]==final[k] for k in s["files"]);parent=c
    assert not g("diff","--name-only",START,rev,"--",*["experiments/expel_"+str(i) for i in range(7)],cwd=clone)
    env=dict(os.environ,OPENBLAS_NUM_THREADS="4",OMP_NUM_THREADS="4",MKL_NUM_THREADS="4")
    for k in list(env):
        if k.startswith("EXPEL") and k.endswith(("_OUT","_WORK","_RUN_DIR")):env.pop(k)
    cmd=[sys.executable,"-E","-u","experiments/expel_7/verify.py",*(["--full"] if a.full else [])]
    run=subprocess.run(cmd,cwd=clone,env=env,capture_output=True);log=(run.stdout+run.stderr).decode("utf8",errors="replace");print(log,flush=True);run.check_returncode();assert not g("status","--porcelain",cwd=clone)
    tip=g("ls-remote",REMOTE,"refs/heads/main").split()[0];put(folder/"verification.json",dict(commit=rev,remote_main=tip,remote=REMOTE,checkout=str(clone),status="clean",full=a.full,checked_utc=datetime.now(timezone.utc).isoformat(),log=log,log_sha256=th(log)))
    print("Verified fresh GitHub checkout",rev,"remote main",tip,flush=True);print(folder/"verification.json",flush=True)
if __name__=="__main__":main()
