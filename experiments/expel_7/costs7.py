"""Keep research fitting, text encoding and evaluation apart from the optional native QA."""
from common7 import *
def build(witness):
    names=("inputs","fit_UV_N","fit_U_V","fit_V_U","N_feedback")
    es={k:{c:get(OUT/("embeddings/"+k+"/manifest.json"))[c] for c in ("seconds","count","chunked","chunks")} for k in names}
    trained=get(OUT/"trained_predictor_manifest.json")["models"]
    fit={n:{m:z["seconds"] for m,z in d.items()} for n,d in trained.items()}
    pred={n:get(OUT/"predictions"/n/"manifest.json") for n in trained};qa=get(OUT/"native_encoding_audit.json")
    return dict(new_environment_executions=0,new_Qwen_generation_calls=0,new_Qwen_input_tokens=0,new_Qwen_output_tokens=0,
        external_fits=len(trained)*3,heads_per_fit=2,model_parameters_modified=dict(Qwen=False,MPNet=False),embedding_stages=es,parallel_input_shard_workers=witness["parallel"],dataset_custody_seconds=witness["dataset"],evaluation_seconds=witness["evaluation"],fit_seconds=fit,forecast_seconds={n:q["seconds"] for n,q in pred.items()},stored_forecasts=sum(q["count"] for q in pred.values()),QA_native_seconds=qa["seconds"],runtime_note="Elapsed wall time per stage; parallel input workers overlap the input coordinator. Training/forecast phases are sequential. QA is separate from research execution.")
def main():
    w=dict(dataset=get(WORK/"dataset_time.json"),evaluation=get(WORK/"evaluation_time.json"),parallel=[get(p) for p in sorted(WORK.glob("parallel_*.json"))])
    put(OUT/"timing_receipts.json",w);put(OUT/"cost_summary.json",build(w))
if __name__=="__main__":main()
