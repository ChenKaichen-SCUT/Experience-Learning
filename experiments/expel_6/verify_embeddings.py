"""Re-encode the original frozen inputs without Qwen calls or environment steps."""
import time
from common6 import *
from decision_memory import encode,key,unpack
from state_context_encoder import backend
def main():
    tic=time.perf_counter();idx=ungz(OUT/"decision_index.json.gz");model=backend()
    docs={key(t):t for t in idx["documents"].values()}
    fresh=encode(model,docs);assert fresh==idx["vectors"],"Bank vector or tokenizer mismatch"
    inputs={}
    for p in sorted((OUT/"episodes/C").glob("*.json.gz")):
        for r in ungz(p)["reviews"]:
            v=r["retrieval"]["vector"];t=r["retrieval"]["query"];h=key(t);entry=(t,{k:v[k] for k in ("tokens","vector_base64")})
            assert h==v["text_sha256"] and inputs.setdefault(h,entry)==entry
    assert len(list((OUT/"episodes/C").glob("*.json.gz")))==32
    for h,(t,original) in sorted(inputs.items()):assert encode(model,{h:t})[h]==original,h
    if "--record" in sys.argv:
        locked(OUT/"embedding_replay.json",dict(encoder_revision=idx["revision"],bank_index_sha256=fh(OUT/"decision_index.json.gz"),
            bank_texts=len(docs),unique_queries=len(inputs),query_vectors_sha256=tag({h:v[1] for h,v in inputs.items()}),
            comparison="exact token metadata and float32 bytes",extra_Qwen_calls=0,extra_environment_steps=0))
    print("Native CPU MPNet bit-for-bit replay:",len(docs),"bank texts,",len(inputs),"unique live queries; zero Qwen calls and zero game steps.",flush=True)
    print("QA seconds",round(time.perf_counter()-tic,3),flush=True)
if __name__=="__main__":main()
