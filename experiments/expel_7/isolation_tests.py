"""Independent negative read checks. No protected content is returned."""
import subprocess
from common7 import *
def probe(n,op):
    from effect_predictor import guard
    guard(n,op);res=[]
    denied=["labels/U.jsonl.gz","labels/V.jsonl.gz","labels/N.jsonl.gz","transition_dataset.jsonl.gz","source_episode_index.jsonl.gz","metrics_summary.json","embeddings/N_feedback/manifest.json"]
    denied+=["training/"+s+".jsonl.gz" for s in ("UV_N","U_V","V_U") if op=="predict" or s!=n]
    for f in denied:
        try:(OUT/f).open("rb").close()
        except PermissionError:res.append(f)
        else:raise AssertionError(f)
    print(json.dumps(dict(split=n,operation=op,denied=res)))
def check():
    return [json.loads(subprocess.check_output([sys.executable,"-E",__file__,"probe",n,op],cwd=ROOT)) for n in ("UV_N","U_V","V_U") for op in ("fit","predict")]
if __name__=="__main__":
    if len(sys.argv)>1:probe(*sys.argv[2:])
    else:put(OUT/"isolation_tests.json",check())
