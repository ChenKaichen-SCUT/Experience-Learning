"""Fresh standalone sparse GitHub checkout and reproducibility test. No local Git object sharing."""
import argparse,tempfile
from datetime import datetime,timezone
from common11 import *
URL="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def run(rev,proxy):
    cli=["git",*(["-c","http.https://github.com.proxy="+proxy] if proxy else [])]
    def g(*args,cwd=ROOT,data=None):return subprocess.check_output([*cli,*args],cwd=cwd,input=data).decode().strip()
    rev=g("rev-parse",rev+"^{commit}");WORK.mkdir(parents=True,exist_ok=True)
    d=Path(tempfile.mkdtemp(prefix="github-"+rev[:10]+"-",dir=WORK));clone=d/"checkout"
    g("clone","--quiet","--single-branch","--branch","main","--depth","16","--filter=blob:none","--no-checkout",URL,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=rev:g("fetch","--quiet","--depth","16","origin",rev,cwd=clone)
    for t in MILE:g("fetch","--quiet","--depth","1","--filter=blob:none","origin","refs/tags/"+t+":refs/tags/"+t,cwd=clone)
    def f(n):return json.loads(g("show",rev+":experiments/expel_11/outputs/"+n+".json",cwd=clone))
    paths={"/.gitattributes","/.gitignore","/AGENTS.md","/experiments/expel_11/","/experiments/expel_7/*.py","/experiments/expel_7/engineering/","/experiments/expel_7/outputs/embeddings/inputs/","/experiments/expel_10/common10.py",
        "/experiments/expel_6/common6.py","/experiments/expel_4/shared4.py","/experiments/expel_3/io3.py"}
    for n in ("checkpoint_manifest","formal_evaluation_freeze"):paths.update("/"+k for k in f(n)["files"])
    for i,names in {0:["test_manifest.json"],1:["independent_manifest.json","cohort_audit_inputs.json"],4:["independent_test_manifest.json"],
        7:["inputs/N.jsonl.gz","transition_dataset.jsonl.gz","predictions/UV_N/forecasts.jsonl.gz"]}.items():
        paths.update(f"/experiments/expel_{i}/outputs/"+n for n in names)
    paths.update("/"+r["source"] for r in f("native_replay_reference")["static"].values())
    g("sparse-checkout","set","--no-cone","--stdin",cwd=clone,data=("\n".join(sorted(paths))+"\n").encode())
    g("checkout","--quiet","--detach",rev,cwd=clone);assert g("rev-parse","HEAD",cwd=clone)==rev and g("remote","get-url","origin",cwd=clone)==URL
    q=subprocess.run([sys.executable,"-E","-u","experiments/expel_11/verify.py","--full"],cwd=clone,capture_output=True)
    log=(q.stdout+q.stderr).decode(errors="replace");print(log,flush=True);q.check_returncode();assert not g("status","--porcelain",cwd=clone)
    refs={k:h for h,k in (s.split() for s in g("ls-remote",URL,"refs/heads/main",*["refs/tags/"+t+"*" for t in MILE]).splitlines())}
    assert refs["refs/heads/main"]==rev and all(refs["refs/tags/"+t+"^{}"]==h for t,h in MILE.items())
    put(d/"verification.json",dict(revision=rev,refs=refs,remote=URL,clean=True,fresh=True,checkout=str(clone),verified_utc=datetime.now(timezone.utc).isoformat(),
        command="python -E -u experiments/expel_11/verify.py --full",log=log,log_sha256=th(log)))
    print(d/"verification.json",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");a=p.parse_args();run(a.commit,a.proxy)
