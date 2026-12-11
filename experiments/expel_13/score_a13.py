"""Post-seal scoring of the native static A paths. May not run before all terminals are fixed."""
from common13 import *
from risk_intervention import safe_score
from online_joint import Risk13, save_vectors
from continuation_policy import visible
from threadpoolctl import threadpool_limits

def main():
    seal=check_stage("outcome_freeze")
    assert seal["count"]==3*len(games())
    risk=Risk13("A_after_seal")
    records=[]
    start=time.perf_counter()
    with threadpool_limits(4):
        for g in games():
            ep=unz(episode_path(g["task_id"],"A"))
            prefix=[]
            for s in ep["trajectory"]:
                state=visible(ep["initial"],prefix)
                command=s["dispatched"]
                probability,error,seconds=safe_score(risk.predict,state,command)
                records.append(dict(t=g["task_id"],step=s["step"],action=command,input_sha256=tag([state,command]),risk=probability,error=error,seconds=seconds,feature_version=risk.version))
                prefix.append(s)
    gzrows(OUT/"A_posthoc_risks.jsonl.gz",records)
    save_vectors()
    if not (OUT/"diagnostic_time.json").exists():put(OUT/"diagnostic_time.json",dict(seconds=time.perf_counter()-start))
    locked(OUT/"diagnostic_freeze.json",dict(outcome_sha256=fh(OUT/"outcome_freeze.json"),files=files(OUT/n for n in ("A_posthoc_risks.jsonl.gz","online_embeddings.jsonl.gz","encoding_events.jsonl","diagnostic_time.json"))))
    print("Scored",len(records),"archived A actions")

if __name__=="__main__":main()
