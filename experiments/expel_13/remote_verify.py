"""Fetch a separate GitHub clone, replay released evidence, and optionally compare original data ZIPs."""
import argparse
import tempfile
from datetime import datetime,timezone
from common13 import *

URL="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"

def run(commit,proxy,archives=None,require_main_tip=False):
    cli=["git"]+(["-c","http.https://github.com.proxy="+proxy] if proxy else [])
    def invoke(*args,cwd=ROOT,data=None):
        return subprocess.check_output(cli+list(args),cwd=cwd,input=data).decode().strip()
    revision=invoke("rev-parse",commit+"^{commit}")
    WORK.mkdir(exist_ok=True,parents=True)
    dest=Path(tempfile.mkdtemp(prefix="github-"+revision[:10]+"-",dir=WORK))
    clone=dest/"checkout"
    invoke("clone","--quiet","--single-branch","--branch","main","--depth","24","--filter=blob:none","--no-checkout",URL,str(clone))
    if invoke("rev-parse","HEAD",cwd=clone)!=revision:invoke("fetch","--quiet","--depth","24","--filter=blob:none","origin",revision,cwd=clone)
    for t in TAGS:invoke("fetch","--quiet","--depth","1","--filter=blob:none","origin","refs/tags/"+t+":refs/tags/"+t,cwd=clone)
    def output(name):
        return json.loads(invoke("show",revision+":experiments/expel_13/outputs/"+name+".json",cwd=clone))
    paths={"/.gitattributes","/.gitignore","/AGENTS.md","/experiments/expel_13/","/experiments/expel_12/","/experiments/expel_11/*.py",
           "/experiments/expel_7/engineering/","/experiments/expel_7/outputs/embeddings/inputs/","/experiments/expel_10/common10.py",
           "/experiments/expel_6/common6.py","/experiments/expel_4/shared4.py","/experiments/expel_3/io3.py",
           "/experiments/expel_7/outputs/source_episode_index.jsonl.gz","/experiments/expel_11/outputs/online_embeddings.jsonl.gz",
           "/experiments/expel_7/outputs/inputs/N.jsonl.gz","/experiments/expel_7/outputs/predictions/UV_N/forecasts.jsonl.gz",
           "/experiments/expel_7/outputs/transition_dataset.jsonl.gz","/protocol/alf0/data.lock.json","/protocol/alf1/environment.lock.json"}
    for name in ("checkpoint_manifest","formal_evaluation_freeze","retrieved_source_audit"):
        paths.update("/"+p for p in output(name)["files"])
    for v in output("checkpoint_manifest")["tags"].values():paths.update("/"+p for p in v.get("original_files",{}))
    for v in output("milestone_source_hashes").values():paths.update("/"+p for p in v["files"])
    paths.update("/"+p for p in output("identity_audit")["source_files"])
    paths.update("/"+r["source"] for r in output("native_replay_reference")["static"].values())
    invoke("sparse-checkout","set","--no-cone","--stdin",cwd=clone,data=("\n".join(sorted(paths))+"\n").encode())
    invoke("checkout","--quiet","--detach",revision,cwd=clone)
    assert invoke("rev-parse","HEAD",cwd=clone)==revision and invoke("remote","get-url","origin",cwd=clone)==URL
    env=os.environ.copy()
    if proxy:env.update(GIT_CONFIG_COUNT="1",GIT_CONFIG_KEY_0="http.https://github.com.proxy",GIT_CONFIG_VALUE_0=proxy)
    commands=[["experiments/expel_13/verify13.py"]]
    if archives:commands.append(["experiments/expel_13/catalog_audit13.py","--archives",str(Path(archives).resolve())])
    logs=[]
    for args in commands:
        response=subprocess.run([sys.executable,"-E","-u",*args],cwd=clone,capture_output=True,env=env)
        log=(response.stdout+response.stderr).decode(errors="replace")
        print(log,flush=True);response.check_returncode();logs.append(log)
    assert not invoke("status","--porcelain",cwd=clone)
    live=invoke("ls-remote",URL,"refs/heads/main",*["refs/tags/"+t+"*" for t in TAGS])
    refs={k:h for h,k in (s.split() for s in live.splitlines())}
    if require_main_tip:assert refs["refs/heads/main"]==revision
    assert all(refs["refs/tags/"+t+"^{}"]==h and refs["refs/tags/"+t]==invoke("rev-parse",t,cwd=clone) for t,h in TAGS.items())
    put(dest/"verification.json",dict(remote=URL,revision=revision,refs=refs,fresh=True,clean=True,checkout=str(clone),commands=commands,
            revision_is_current_main=refs["refs/heads/main"]==revision,original_release_archive_bytes_rechecked=bool(archives),
            logs=logs,log_sha256=tag(logs),verified_utc=datetime.now(timezone.utc).isoformat()))
    print(dest/"verification.json",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");p.add_argument("--archives")
    p.add_argument("--require-main-tip",action="store_true")
    a=p.parse_args();run(a.commit,a.proxy,a.archives,a.require_main_tip)
