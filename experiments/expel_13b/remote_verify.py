"""Verify the published study in a fresh GitHub checkout, with optional comparison to original ALFWorld ZIPs."""
import argparse
import tempfile
from datetime import datetime,timezone
from common13b import *

URL="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"

def main(rev,proxy,archives,tip):
    cli=["git"]+(["-c","http.https://github.com.proxy="+proxy] if proxy else [])
    def call(*args,cwd=ROOT,data=None):
        return subprocess.check_output(cli+list(args),cwd=cwd,input=data).decode().strip()
    commit=call("rev-parse",rev+"^{commit}")
    WORK.mkdir(exist_ok=True,parents=True)
    dest=Path(tempfile.mkdtemp(prefix="github-"+commit[:10]+"-",dir=WORK));clone=dest/"checkout"
    call("clone","--quiet","--no-checkout","--filter=blob:none","--single-branch","--branch","main",URL,str(clone))
    if call("rev-parse","HEAD",cwd=clone)!=commit:call("fetch","--quiet","--filter=blob:none","origin",commit,cwd=clone)
    for t in TAGS:call("fetch","--quiet","--filter=blob:none","origin","refs/tags/"+t+":refs/tags/"+t,cwd=clone)
    def artifact(phase,name):
        return json.loads(call("show",commit+":experiments/expel_"+phase+"/outputs/"+name+".json",cwd=clone))
    paths={"/.gitignore","/.gitattributes","/AGENTS.md","/experiments/expel_0/capacity.py","/experiments/expel_13b/","/experiments/expel_13/","/experiments/expel_12/",
        "/experiments/expel_11/*.py","/experiments/expel_7/engineering/","/experiments/expel_7/outputs/embeddings/inputs/",
        "/experiments/expel_10/common10.py","/experiments/expel_6/common6.py","/experiments/expel_4/shared4.py","/experiments/expel_3/io3.py",
        "/experiments/expel_7/outputs/source_episode_index.jsonl.gz","/experiments/expel_11/outputs/online_embeddings.jsonl.gz",
        "/experiments/expel_11/outputs/task_comparison.csv","/experiments/expel_11/outputs/metrics_summary.json",
        "/experiments/expel_7/outputs/inputs/N.jsonl.gz","/experiments/expel_7/outputs/predictions/UV_N/forecasts.jsonl.gz",
        "/experiments/expel_7/outputs/transition_dataset.jsonl.gz","/protocol/alf0/data.lock.json","/protocol/alf1/environment.lock.json"}
    for phase in ("13","13b"):
        for name in ("checkpoint_manifest","formal_evaluation_freeze","retrieved_source_audit"):
            paths.update("/"+p for p in artifact(phase,name)["files"])
        paths.update("/"+p for p in artifact(phase,"identity_audit")["source_files"])
        paths.update("/"+row["source"] for row in artifact(phase,"native_replay_reference")["static"].values())
    for v in artifact("13","milestone_source_hashes").values():paths.update("/"+p for p in v["files"])
    for v in artifact("13","checkpoint_manifest")["tags"].values():paths.update("/"+p for p in v.get("original_files",{}))
    call("sparse-checkout","set","--no-cone","--stdin",cwd=clone,data=("\n".join(sorted(paths))+"\n").encode())
    call("checkout","--quiet","--detach",commit,cwd=clone)
    assert call("rev-parse","HEAD",cwd=clone)==commit and call("remote","get-url","origin",cwd=clone)==URL
    env=os.environ.copy()
    if proxy:env.update(GIT_CONFIG_COUNT="1",GIT_CONFIG_KEY_0="http.https://github.com.proxy",GIT_CONFIG_VALUE_0=proxy)
    jobs=[["experiments/expel_13b/run.py","verify"]]
    if archives:
        jobs+=[["experiments/expel_13/catalog_audit13.py","--archives",str(Path(archives).resolve())],
               ["experiments/expel_13b/verify_sources13b.py","--archives",str(Path(archives).resolve())]]
    logs=[]
    for args in jobs:
        job_env=env.copy()
        if args[0].startswith("experiments/expel_13/"):
            job_env["EXPEL13_OUT"]=str(clone/"experiments/expel_13/outputs")
        p=subprocess.run([sys.executable,"-E","-u",*args],cwd=clone,capture_output=True,env=job_env)
        log=(p.stdout+p.stderr).decode(errors="replace");print(log,flush=True);p.check_returncode();logs.append(log)
    assert not call("status","--porcelain",cwd=clone)
    live=call("ls-remote",URL,"refs/heads/main",*["refs/tags/"+t+"*" for t in TAGS])
    refs={n:h for h,n in (s.split() for s in live.splitlines())}
    assert all(refs["refs/tags/"+t+"^{}"]==h and refs["refs/tags/"+t]==call("rev-parse",t,cwd=clone) for t,h in TAGS.items())
    if tip:assert refs["refs/heads/main"]==commit
    proof=dest/"verification.json"
    put(proof,dict(commit=commit,remote=URL,fresh_checkout=str(clone),clean=True,refs=refs,checked_official_zips=bool(archives),
             commands=jobs,outputs=logs,log_sha256=tag(logs),verified_utc=datetime.now(timezone.utc).isoformat()))
    print(proof,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");p.add_argument("--archives");p.add_argument("--require-main-tip",action="store_true")
    args=p.parse_args();main(args.commit,args.proxy,args.archives,args.require_main_tip)
