"""Offline stages and empty-directory replay. Qwen and environment runtimes are never imported."""
import argparse,shutil,subprocess,tempfile
from common9 import *

def call(script,*args,env=None):
    subprocess.run([sys.executable,"-E","-u",str(HERE/(script+".py")),*args],cwd=ROOT,env=env,check=True)
def replay(dest,full_data=True):
    dest=Path(dest)
    if dest.exists() and any(dest.iterdir()):raise ValueError("Use a fresh output directory")
    dest.mkdir(parents=True,exist_ok=True);ref=HERE/"outputs";env=dict(os.environ,EXPEL9_OUT=str(dest.resolve()))
    shutil.copy2(ref/"checkpoint_manifest.json",dest)
    for k in ("build_progress_graph","build_progress_labels","audit_progress_labels","prepare_splits"):call(k,env=env)
    call("state_texts","prepare",env=env)
    for k in ["new_texts.jsonl.gz","plan.json"]:assert fh(dest/"embedding"/k)==fh(ref/"embedding"/k)
    for p in sorted((ref/"embedding").glob("part-*")):shutil.copy2(p,dest/"embedding"/p.name)
    call("state_texts","seal",env=env)
    for k in ("freeze","fit","models","predict","seal","evaluate"):call("run",k,env=env)
    from freezes import DATA,EVAL
    names=[*DATA,*EVAL,"progress_split_manifest.json","algorithm_freeze.json","state_distance_predictions.jsonl.gz","action_progress_predictions.jsonl.gz"]
    names += ["models/"+s+"/"+kind+".npz" for s in SPLITS for kind in ("state","progress")]
    names += ["training/"+s+"/"+kind+".jsonl.gz" for s in SPLITS for kind in ("state","progress")]
    check(dest,hashes(ref,names));print("Byte-identical ExpeL-9 replay",len(names),"scientific artifacts",flush=True)
    return names

def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["data","freeze","fit","models","predict","seal","evaluate","verify","replay","encode","native-audit"])
    p.add_argument("--split",choices=SPLITS);p.add_argument("--kind",choices=["state","progress"]);p.add_argument("--full",action="store_true")
    p.add_argument("--out");p.add_argument("--runtime");a=p.parse_args()
    if a.stage=="replay":
        if a.out:print(Path(a.out).resolve());replay(Path(a.out).resolve())
        else:
            w=ROOT/".local/expel9";w.mkdir(exist_ok=True,parents=True);d=Path(tempfile.mkdtemp(prefix="replay-",dir=w));print(d);replay(d)
    elif a.stage=="verify":call("verify",*(["--full"] if a.full else []))
    elif a.stage=="data":
        for k in ("build_progress_graph","build_progress_labels","audit_progress_labels"):call(k)
        if get(OUT/"progress_dataset_summary.json")["phase_C"]["training_permitted"]:
            call("prepare_splits");call("state_texts","prepare")
    elif a.stage in ("encode","native-audit"):
        rt=a.runtime or str(ROOT/".local/fd2/env/Scripts/python.exe")
        if a.stage=="encode":
            subprocess.run([rt,"-E","-u",str(HERE/"state_texts.py"),"0",str(get(OUT/"embedding/plan.json")["shards"])],check=True)
            call("state_texts","seal")
        else:subprocess.run([rt,"-E","-u",str(HERE/"native_audit.py")],check=True)
    elif a.stage in ("fit","predict"):
        for s in ((a.split,) if a.split else SPLITS):
            for kind in ((a.kind,) if a.kind else ("state","progress")):
                call("state_distance_predictor" if kind=="state" else "relative_progress_predictor",a.stage,s)
    elif a.stage=="evaluate":call("evaluate_progress");call("freezes","evaluation")
    else:call("freezes",dict(freeze="algorithm",models="models",seal="predictions")[a.stage])
if __name__=="__main__":main()
