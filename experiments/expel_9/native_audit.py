"""Optional pinned local MPNet proof: every new token sequence and complete deterministic native shards."""
import argparse,time
from common9 import *

def audit(record=False):
    import gzip
    import numpy as np
    sys.path.extend(c7.envpaths())
    from state_context_encoder import backend,vectors
    tick=time.perf_counter();m=backend();rows=lines(OUT/"embedding/new_texts.jsonl.gz")
    meta=[];plan=get(OUT/"embedding/manifest.json")
    for stem,h in sorted(plan["parts"].items()):
        q=get(OUT/"embedding"/(stem+".json"));meta+=q["metadata"]
    assert len(rows)==len(meta)
    for j in range(0,len(rows),96):
        ids=m.tokenizer([r["text"] for r in rows[j:j+96]],add_special_tokens=False,truncation=False)["input_ids"]
        for k,(r,seq) in enumerate(zip(rows[j:j+96],ids,strict=True),j):
            q=meta[k];assert th(r["text"])==r["key"] and tag(seq)==q["token_ids_sha256"] and len(seq)==q["content_tokens"]
            assert q["chunk_sizes"]==([min(382,len(seq)-i) for i in range(0,len(seq),382)] or [0])
    chosen={min(range(plan["shards"]),key=lambda j:tag([42,j])),max(range(len(meta)),key=lambda i:meta[i]["content_tokens"])//128}
    n=0
    for j in sorted(chosen):
        batch=rows[j*128:j*128+128];v,_=vectors(m,{r["key"]:r["text"] for r in batch})
        original=np.frombuffer(gzip.decompress((OUT/"embedding"/f"part-{j:04}.f32.gz").read_bytes()),dtype="<f4").reshape(-1,768)
        assert np.array_equal(original,np.stack([v[r["key"]] for r in batch]));n+=len(batch)
    result=dict(native_revision=plan["native_revision"],token_sequences=len(rows),shards=sorted(chosen),bitwise_vectors=n,
                all_content_tokens_checked=True,no_new_environment_or_Qwen=True)
    if record:put(OUT/"native_verification.json",result);put(OUT/"costs/native_qa.json",dict(seconds=time.perf_counter()-tick))
    else:assert get(OUT/"native_verification.json")==result
    print(result,flush=True)
if __name__=="__main__":audit("--record" in sys.argv)
