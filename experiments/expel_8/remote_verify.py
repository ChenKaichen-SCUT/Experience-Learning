"""Verify a fresh partial clone from GitHub including every original receipt required by the audit."""
import argparse
import json
import subprocess
import tempfile
from datetime import datetime,timezone
from common8 import *

def run(commit,proxy=None,full=True):
    git=["git",*(["-c","http.https://github.com.proxy="+proxy] if proxy else [])]
    def g(*args,cwd=ROOT,stdin=None):
        return subprocess.check_output([*git,*args],cwd=cwd,input=stdin).decode("utf8").strip()
    def remote_tag():
        lines=g("ls-remote",REMOTE,"refs/tags/"+TAG+"*").splitlines()
        return {k:v for v,k in (x.split() for x in lines)}
    rev=g("rev-parse",commit+"^{commit}")
    work=ROOT/".local/expel8";work.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix="github-"+rev[:10]+"-",dir=work));clone=folder/"checkout"
    print("Cloning from GitHub into a fresh object database",flush=True)
    g("clone","--quiet","--branch","main","--single-branch","--depth","12","--filter=blob:none","--no-checkout",REMOTE,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=rev:g("fetch","--quiet","--depth","12","origin",rev,cwd=clone)
    g("fetch","--quiet","origin","refs/tags/"+TAG+":refs/tags/"+TAG,cwd=clone)
    def blob(path):return json.loads(g("show",rev+":experiments/expel_8/outputs/"+path,cwd=clone))
    cp=blob("checkpoint_manifest.json");raw_files=blob("raw_receipt_files.json")
    assert remote_tag()["refs/tags/"+TAG+"^{}"]==cp["remote_peeled_commit"]==BASE
    paths={"/.gitattributes","/.gitignore","/AGENTS.md","/README.md","/experiments/expel_8/",
           "/experiments/expel_7/*.py","/experiments/expel_7/engineering/","/experiments/expel_7/outputs/embeddings/inputs/"}
    paths.update("/experiments/expel_7/outputs/"+p for p in cp["referenced_files"])
    paths.update("/experiments/expel_7/outputs/models/"+s+"/"+m+"/parameters.npz" for s in SPLITS for m in ("M0","M1","M2"))
    paths.update("/"+p for p in raw_files)
    print("Checking out the full research release, frozen dependencies and original receipts",flush=True)
    g("sparse-checkout","set","--no-cone","--stdin",cwd=clone,stdin=("\n".join(sorted(paths))+"\n").encode())
    g("checkout","--quiet","--detach",rev,cwd=clone)
    assert g("rev-parse","HEAD",cwd=clone)==rev and g("remote","get-url","origin",cwd=clone)==REMOTE
    env={k:v for k,v in os.environ.items() if not (k.startswith("EXPEL") and k.endswith(("_OUT","_WORK","_RUN_DIR")))}
    print("Verifying released objects and numerical evidence",flush=True)
    cmd=[sys.executable,"-E","-u","experiments/expel_8/verify.py",*(["--full"] if full else [])]
    v=subprocess.run(cmd,cwd=clone,env=env,capture_output=True)
    log=(v.stdout+v.stderr).decode("utf8",errors="replace");print(log,flush=True);v.check_returncode()
    assert not g("status","--porcelain",cwd=clone)
    tip=g("ls-remote",REMOTE,"refs/heads/main").split()[0]
    receipt=dict(clone=str(clone),remote=REMOTE,verified_commit=rev,remote_main_at_verification=tip,
        remote_tag=remote_tag(),verified_utc=datetime.now(timezone.utc).isoformat(),fresh_clone=True,
        clean=True,full=full,verification_log=log,log_sha256=sha(log.encode()))
    put(folder/"verification.json",receipt)
    print("Verified remote commit",rev,"; remote main",tip,flush=True)
    print(folder/"verification.json",flush=True)
    return receipt

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy")
    p.add_argument("--full",action="store_true",help="accepted explicitly; full verification is the default")
    a=p.parse_args();run(a.commit,a.proxy)
