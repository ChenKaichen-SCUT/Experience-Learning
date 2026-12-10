"""Fresh GitHub checkout without local object alternates, with all experiment inputs used by verification."""
import argparse,tempfile
from datetime import datetime,timezone
from common10 import *
URL="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
def run(rev,proxy):
    cli=["git",*(["-c","http.https://github.com.proxy="+proxy] if proxy else [])]
    def g(*a,cwd=ROOT,data=None):return subprocess.check_output([*cli,*a],cwd=cwd,input=data).decode().strip()
    revision=g("rev-parse",rev+"^{commit}");d=Path(tempfile.mkdtemp(prefix="github-"+revision[:10]+"-",dir=WORK));clone=d/"checkout"
    g("clone","--quiet","--single-branch","--branch","main","--depth","16","--filter=blob:none","--no-checkout",URL,str(clone))
    if g("rev-parse","HEAD",cwd=clone)!=revision:g("fetch","--quiet","--depth","16","origin",revision,cwd=clone)
    for t in MILE:g("fetch","--quiet","--depth","1","--filter=blob:none","origin","refs/tags/"+t+":refs/tags/"+t,cwd=clone)
    paths={"/.gitattributes","/.gitignore","/AGENTS.md","/experiments/expel_10/","/experiments/expel_7/*.py","/experiments/expel_7/engineering/","/experiments/expel_9/*.py","/experiments/expel_4/shared4.py","/experiments/expel_3/io3.py","/experiments/expel_6/native_adapter.py","/experiments/expel_6/common6.py"}
    def file(p):return json.loads(g("show",revision+":"+p,cwd=clone))
    for name in ("checkpoint_manifest","controlled_execution_freeze","formal_evaluation_freeze"):
        m=file("experiments/expel_10/outputs/"+name+".json");paths.update("/"+k for k in m.get("sha256",m.get("files",{})))
    for i,fs in {0:["test_manifest.json"],1:["cohort_audit_inputs.json","independent_manifest.json"],4:["independent_test_manifest.json","task_comparison.csv"],
        7:["inputs/N.jsonl.gz","predictions/UV_N/forecasts.jsonl.gz","transition_dataset.jsonl.gz","embeddings/inputs/"],
        9:["forecasts/UV_N/progress.jsonl.gz","forecasts/UV_N/state.jsonl.gz","embedding/"]}.items():
        paths.update(f"/experiments/expel_{i}/outputs/"+s for s in fs)
    packet=subprocess.check_output([*cli,"show",revision+":experiments/expel_10/outputs/controlled_prefix_packets.json.gz"],cwd=clone)
    import csv,io
    source_csv=g("show",revision+":experiments/expel_4/outputs/task_comparison.csv",cwd=clone)
    statics={(r["t"],r["arm"]):r["receipt_file"] for r in csv.DictReader(io.StringIO(source_csv)) if r["arm"] in ("B0","B1")}
    for s in json.loads(gzip.decompress(packet)):
        paths.update("/"+q["locator"].partition("#")[0] for q in [s["prefix_source"],*[v["source"] for v in s["arms"].values()]])
        paths.update("/experiments/expel_4/outputs/"+statics[s["t"],k] for k in ("B0","B1"))
    g("sparse-checkout","set","--no-cone","--stdin",cwd=clone,data=("\n".join(sorted(paths))+"\n").encode());g("checkout","--quiet","--detach",revision,cwd=clone)
    assert g("rev-parse","HEAD",cwd=clone)==revision and g("remote","get-url","origin",cwd=clone)==URL
    check=subprocess.run([sys.executable,"-E","-u","experiments/expel_10/verify.py","--full"],cwd=clone,capture_output=True)
    log=(check.stdout+check.stderr).decode(errors="replace");print(log,flush=True);check.check_returncode()
    assert not g("status","--porcelain",cwd=clone)
    refs={v:h for h,v in (s.split() for s in g("ls-remote",URL,"refs/heads/main",*["refs/tags/"+t+"*" for t in MILE]).splitlines())}
    assert refs["refs/heads/main"]==revision and all(refs["refs/tags/"+t+"^{}"]==h for t,h in MILE.items())
    put(d/"verification.json",dict(revision=revision,remote=URL,refs=refs,clean=True,fresh=True,command="python -E -u experiments/expel_10/verify.py --full",
        verified_utc=datetime.now(timezone.utc).isoformat(),log=log,sha256=th(log),checkout=str(clone)))
    print(d/"verification.json",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--commit",default="HEAD");p.add_argument("--proxy");a=p.parse_args();WORK.mkdir(parents=True,exist_ok=True);run(a.commit,a.proxy)

