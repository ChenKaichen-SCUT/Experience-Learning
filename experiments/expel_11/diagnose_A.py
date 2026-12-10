"""Post-outcome scoring of copied visible A prefixes; never imported by the live actor."""
from common11 import *
sys.path.extend(envpaths())
from threadpoolctl import threadpool_limits
from continuation_policy import visible
from risk_intervention import safe_score
from risk_predictor import Risk,freeze_vectors
def main():
    seal=get(OUT/"outcome_freeze.json");assert len(seal["files"])==64 and all(fh(ROOT/k)==h for k,h in seal["files"].items())
    risk=Risk("A_after_outcome_freeze");rows=[]
    with threadpool_limits(4):
        for f in sorted((OUT/"episodes/A").glob("*.gz")):
            ep=unz(f);steps=[]
            for s in ep["trajectory"]:
                b=visible(ep["initial"],steps);a=s["dispatched"];p,err,secs=safe_score(risk.predict,b,a)
                rows.append(dict(t=ep["t"],step=s["step"],input_sha256=tag([b,a]),action=a,risk=p,error=err,seconds=secs,feature_version=risk.version));steps.append(s)
    gzrows(OUT/"A_posthoc_risks.jsonl.gz",rows);n=freeze_vectors()
    locked(OUT/"diagnostic_freeze.json",dict(outcome_freeze=fh(OUT/"outcome_freeze.json"),A_predictions=fh(OUT/"A_posthoc_risks.jsonl.gz"),embedding_archive=fh(OUT/"online_embeddings.jsonl.gz"),new_vectors=n,diagnostic_script=fh(HERE/"diagnose_A.py")))
    print("A decisions scored after result seal",len(rows),"released new vectors",n,flush=True)
if __name__=="__main__":main()
