"""Fresh stand-alone GitHub clone. Fetch all scientific dependencies and original receipts."""
import argparse,json,subprocess,tempfile
from datetime import datetime,timezone
from common9 import *

def run(revision,proxy=None):
    git=["git",*(["-c","http.https://github.com.proxy="+proxy] if proxy else [])]
    def g(*a,cwd=ROOT,data=None):return subprocess.check_output([*git,*a],cwd=cwd,input=data).decode().strip()
    rev=g("rev-parse",revision+"^{commit}");work=ROOT/".local/expel9";work.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix="github-"+rev[:10]+"-",dir=work));clone=folder/"checkout"
    print("Creating fresh GitHub checkout",rev,flush=True)
    g("clone","--quiet","--single-branch","--branch","main","--depth","14","--filter=blob:none","--no-checkout",REMOTE,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=rev:g("fetch","--quiet","--depth","14","origin",rev,cwd=clone)
    g("fetch","--quiet","origin","refs/tags/"+TAG+":refs/tags/"+TAG,cwd=clone)
    def blob(p):return json.loads(g("show",rev+":"+p,cwd=clone))
    cp=blob("experiments/expel_9/outputs/checkpoint_manifest.json");files=blob("experiments/expel_8/outputs/raw_receipt_files.json")
    inc={"/.gitattributes","/.gitignore","/AGENTS.md","/README.md","/experiments/expel_9/","/experiments/expel_7/*.py",
         "/experiments/expel_7/engineering/","/experiments/expel_7/outputs/feature_config.json","/experiments/expel_7/outputs/embeddings/inputs/"}
    for n,k in ((7,"E7"),(8,"E8")):inc.update("/experiments/expel_"+str(n)+"/outputs/"+q for q in cp[k])
    inc.update("/"+q for q in cp["other"]);inc.update("/"+q for q in files)
    g("sparse-checkout","set","--no-cone","--stdin",cwd=clone,data=("\n".join(sorted(inc))+"\n").encode())
    g("checkout","--quiet","--detach",rev,cwd=clone);assert g("rev-parse","HEAD",cwd=clone)==rev and g("remote","get-url","origin",cwd=clone)==REMOTE
    print("Rebuilding witnessed labels, both predictors and independent scoring from released data",flush=True)
    env={k:v for k,v in os.environ.items() if not(k.startswith("EXPEL") and k.endswith(("_OUT","_RUN_DIR","_WORK")))}
    proc=subprocess.run([sys.executable,"-E","-u","experiments/expel_9/verify.py","--full"],cwd=clone,env=env,capture_output=True)
    log=(proc.stdout+proc.stderr).decode("utf8",errors="replace");print(log,flush=True);proc.check_returncode()
    assert not g("status","--porcelain",cwd=clone)
    remote={k:v for v,k in (l.split() for l in g("ls-remote",REMOTE,"refs/heads/main","refs/tags/"+TAG+"*").splitlines())}
    assert remote["refs/tags/"+TAG+"^{}"]==OLD
    put(folder/"verification.json",dict(revision=rev,remote=REMOTE,checkout=str(clone),clean=True,fresh=True,full=True,remote_refs=remote,
        verified_utc=datetime.now(timezone.utc).isoformat(),verification_log=log,log_sha256=th(log)))
    print("Verified",rev,"remote main",remote["refs/heads/main"],flush=True);print(folder/"verification.json",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");p.add_argument("--full",action="store_true")
    a=p.parse_args();run(a.commit,a.proxy)
