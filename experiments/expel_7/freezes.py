"""Freeze files in separate Git commits before fitting, forecasting and evaluation."""
import subprocess
from common7 import *
DIRS=("UV_N","U_V","V_U");MODES=("M0","M1","M2")
def mapfiles(paths):return {p.relative_to(OUT).as_posix():fh(p) for p in sorted(set(paths))}
def files(path):return [p for p in path.rglob("*") if p.is_file()]
def gitseal(stage,ps):
    ns=[rel(p) for p in ps];marker=WORK/(stage+"_commit.txt");WORK.mkdir(parents=True,exist_ok=True)
    def run(*a):return subprocess.check_output(["git",*a],cwd=ROOT,text=True).strip()
    if marker.exists():
        rev=marker.read_text().strip();assert run("diff","--name-only",rev,"--",*ns)=="";return rev
    run("add","--",*ns);run("diff","--cached","--check");run("commit","--quiet","--only","-m","Freeze ExpeL-7 "+stage+" before the next offline stage","--",*ns)
    rev=run("rev-parse","HEAD");raw(marker,(rev+"\n").encode());print(stage,rev,flush=True);return rev
def seal(stage,record=False):
    if stage=="features":
        P=files(OUT/"features")+files(OUT/"embeddings/inputs")+sum((files(OUT/("embeddings/fit_"+s)) for s in DIRS),[])
        src=[p for p in HERE.glob("*.py") if p.name in ("common7.py","build_transition_dataset.py","split_transitions.py","state_action_encoder.py","effect_predictor.py","freezes.py","evaluate_predictions.py","evaluate_candidate_pairs.py","analyze_results.py","evaluate_terminal.py","sequence7.py","encode_input_parts.py")]
        assert all((OUT/("embeddings/fit_"+s)/"manifest.json").exists() for s in DIRS) and (OUT/"embeddings/inputs/manifest.json").exists()
        name="feature_freeze.json";v=dict(start=START,code={p.name:fh(p) for p in src},design=fh(HERE/"design.json"),split=fh(OUT/"split_manifest.json"),archive=mapfiles(P));st=[*src,*P]
    elif stage=="models":
        P=files(OUT/"models");name="trained_predictor_manifest.json"
        v=dict(feature_freeze=fh(OUT/"feature_freeze.json"),models={s:{m:get(OUT/"models"/s/m/"fit.json") for m in MODES} for s in DIRS},archive=mapfiles(P));st=P
    else:
        assert stage=="forecasts";P=files(OUT/"predictions");name="prediction_freeze.json";pub=OUT/"effect_predictions.jsonl.gz"
        gzrows(pub,(dict(r,vector_file="predictions/"+s+"/"+r["vector_shard"]) for s in DIRS for r in lines(OUT/"predictions"/s/"forecasts.jsonl.gz")))
        v=dict(models=fh(OUT/"trained_predictor_manifest.json"),combined_forecasts=fh(pub),archive=mapfiles(P),directions={s:get(OUT/"predictions"/s/"manifest.json")["count"] for s in DIRS});st=[pub,*P]
    p=OUT/name;locked(p,v)
    if record:gitseal(stage,[*st,p])
if __name__=="__main__":seal(sys.argv[1],"--git" in sys.argv)
