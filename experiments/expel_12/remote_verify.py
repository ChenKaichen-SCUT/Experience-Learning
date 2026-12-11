"""Fetch a clean independent GitHub checkout, verify all evidence, and compare live refs."""
import argparse,tempfile
from datetime import datetime,timezone
from common12 import *
URL="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def run(revision,proxy=None):
    cmd=["git",*(["-c","http.https://github.com.proxy="+proxy] if proxy else [])]
    def invoke(*args,cwd=ROOT,stdin=None):return subprocess.check_output([*cmd,*args],cwd=cwd,input=stdin).decode().strip()
    rev=invoke("rev-parse",revision+"^{commit}")
    WORK.mkdir(exist_ok=True,parents=True);d=Path(tempfile.mkdtemp(prefix="github-"+rev[:10]+"-",dir=WORK));clone=d/"checkout"
    invoke("clone","--quiet","--single-branch","--branch","main","--depth","24","--filter=blob:none","--no-checkout",URL,str(clone))
    if invoke("rev-parse","HEAD",cwd=clone)!=rev:invoke("fetch","--quiet","--depth","24","origin",rev,cwd=clone)
    for t in MILE:invoke("fetch","--quiet","--depth","1","--filter=blob:none","origin","refs/tags/"+t+":refs/tags/"+t,cwd=clone)
    def archive_file(path):return json.loads(invoke("show",rev+":"+path,cwd=clone))
    paths={"/.gitattributes","/.gitignore","/AGENTS.md","/experiments/expel_12/","/experiments/expel_7/*.py","/experiments/expel_7/engineering/","/experiments/expel_7/outputs/embeddings/inputs/","/experiments/expel_11/common11.py","/experiments/expel_11/outputs/episodes/","/experiments/expel_10/common10.py","/experiments/expel_6/common6.py","/experiments/expel_4/shared4.py","/experiments/expel_3/io3.py"}
    paths.update("/"+k for k in archive_file("experiments/expel_12/outputs/checkpoint_manifest.json")["files"])
    paths.update("/"+k for k in archive_file("experiments/expel_12/outputs/retrieved_source_audit.json")["files"])
    paths.update("/"+v["source"] for v in archive_file("experiments/expel_11/outputs/native_replay_reference.json")["static"].values())
    invoke("sparse-checkout","set","--no-cone","--stdin",cwd=clone,stdin=("\n".join(sorted(paths))+"\n").encode())
    invoke("checkout","--quiet","--detach",rev,cwd=clone)
    assert invoke("rev-parse","HEAD",cwd=clone)==rev and invoke("remote","get-url","origin",cwd=clone)==URL
    env=os.environ.copy()
    if proxy:env.update(GIT_CONFIG_COUNT="1",GIT_CONFIG_KEY_0="http.https://github.com.proxy",GIT_CONFIG_VALUE_0=proxy)
    ver=subprocess.run([sys.executable,"-E","-u","experiments/expel_12/verify.py"],cwd=clone,capture_output=True,env=env)
    msg=(ver.stdout+ver.stderr).decode(errors="replace");print(msg,flush=True);ver.check_returncode()
    assert not invoke("status","--porcelain",cwd=clone)
    refs={k:h for h,k in (s.split() for s in invoke("ls-remote",URL,"refs/heads/main",*["refs/tags/"+t+"*" for t in MILE]).splitlines())}
    assert refs["refs/heads/main"]==rev and all(refs["refs/tags/"+t+"^{}"]==h for t,h in MILE.items())
    put(d/"verification.json",dict(remote=URL,revision=rev,refs=refs,fresh=True,clean=True,checkout=str(clone),verified_utc=datetime.now(timezone.utc).isoformat(),command="python -E -u experiments/expel_12/verify.py",log=msg,log_sha256=th(msg)))
    print(d/"verification.json")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--commit",default="HEAD");a.add_argument("--proxy");v=a.parse_args();run(v.commit,v.proxy)
