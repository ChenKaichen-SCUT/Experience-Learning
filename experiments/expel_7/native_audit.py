"""Optional native QA. Re-tokenize every distinct input/target and replay frozen vector batches."""
import argparse
from common7 import *
from state_action_encoder import inputs,targettexts,storage,vectors_from
STAGES=("inputs","fit_UV_N","fit_U_V","fit_V_U","N_feedback")
def main():
    p=argparse.ArgumentParser();p.add_argument("--full",action="store_true");p.add_argument("--record",action="store_true");a=p.parse_args()
    assert (OUT/"prediction_freeze.json").exists()
    import numpy as np
    sys.path.extend(envpaths());from state_context_encoder import backend,vectors
    tick=time.perf_counter();m=backend();result={}
    for stage in STAGES:
        arr=inputs()[0] if stage=="inputs" else targettexts("N") if stage=="N_feedback" else {th(x["visible"]):x["visible"] for x in lines(OUT/"training"/(stage[4:]+".jsonl.gz"))}
        meta=lines(storage(stage)/"texts.jsonl.gz");old=vectors_from(stage);keys=sorted(arr)
        assert [q["key"] for q in meta]==keys and set(old)==set(arr)
        for j in range(0,len(keys),96):
            batch=keys[j:j+96];tok=m.tokenizer([arr[k] for k in batch],add_special_tokens=False,truncation=False)["input_ids"]
            for q,ids in zip(meta[j:j+96],tok,strict=True):
                assert len(ids)==q["content_tokens"] and tag(ids)==q["token_ids_sha256"]
                assert q["chunk_sizes"]==([min(382,len(ids)-i) for i in range(0,len(ids),382)] or [0])
        parts=range((len(keys)+255)//256)
        chosen=list(parts) if a.full else sorted({min(parts,key=lambda x:tag([42,stage,x])),max(range(len(meta)),key=lambda v:meta[v]["content_tokens"])//256})
        checked=0
        for j in chosen:
            ks=keys[j*256:j*256+256];vs,_=vectors(m,{k:arr[k] for k in ks})
            for k in ks:assert np.array_equal(vs[k],old[k]),(stage,k)
            checked+=len(ks)
        result[stage]=dict(tokenizations=len(keys),max_tokens=max(q["content_tokens"] for q in meta),selected_native_batches=chosen,exact_reencoded_vectors=checked);print(stage,result[stage],flush=True)
    if a.record:put(OUT/"native_encoding_audit.json",dict(mode="all" if a.full else "seeded_and_longest_whole_batches",results=result,seconds=time.perf_counter()-tick,additional_Qwen_calls=0,additional_environment_steps=0))
if __name__=="__main__":main()
