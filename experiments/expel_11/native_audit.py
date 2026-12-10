"""Optional CPU-only independent regeneration of all newly encoded texts, preserving original batching."""
import base64
import numpy as np
from common11 import *
def check():
    from risk_predictor import RISK_SHA
    sys.path.extend(envpaths())
    from state_context_encoder import backend,vectors
    tic=time.perf_counter();m=backend();rs={r["key"]:r for r in stream(OUT/"online_embeddings.jsonl.gz")};seen=set();mx=0.;bitwise=0;chunks=0
    for e in lines(OUT/"encoding_events.jsonl"):
        ks=e["keys"];assert not seen.intersection(ks);seen.update(ks)
        v,meta=vectors(m,{k:rs[k]["text"] for k in ks})
        for k in ks:
            assert meta[k]==rs[k]["metadata"] and th(rs[k]["text"])==k
            orig=np.frombuffer(base64.b64decode(rs[k]["f32"]),dtype="<f4");err=float(np.max(np.abs(v[k]-orig)));mx=max(mx,err)
            assert err<2e-6;bitwise+=int(np.array_equal(v[k],orig));chunks+=len(meta[k]["chunk_sizes"])
    assert seen==set(rs)
    return dict(unique_texts=len(seen),bitwise_identical_vectors=bitwise,max_abs_vector_error=mx,verified_native_chunks=chunks,seconds=time.perf_counter()-tic,new_Qwen_calls=0,new_environment_actions=0,embedding_archive=fh(OUT/"online_embeddings.jsonl.gz"))
if __name__=="__main__":
    r=check()
    if "--record" in sys.argv:put(OUT/"native_encoding_audit.json",r)
    else:
        old=get(OUT/"native_encoding_audit.json");assert r["unique_texts"]==old["unique_texts"] and r["embedding_archive"]==old["embedding_archive"]
    print(r,flush=True)
