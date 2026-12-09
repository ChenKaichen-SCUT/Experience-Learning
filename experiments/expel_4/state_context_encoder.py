"""Encode all visible tokens with frozen MPNet. Compute train geometry before admitting test vectors."""
from collections import defaultdict
import gzip
import math
import struct
import time

from shared4 import OUT,ROOT,THREE,ZERO,fh,get,gz,jl,put,raw,sha,tag,ungz


def key(text): return sha(text.encode())
def parts(s):
    initial=s["initial_context"].replace("\n"," ")
    steps=["Action: "+a+"\nObservation: "+o for a,o in zip(s["executed_actions"],s["visible_environment_feedback"],strict=True)]
    return [initial,*steps]

def backend():
    import torch
    from sentence_transformers import SentenceTransformer
    folder=ROOT/".local/models/all-mpnet-base-v2"
    info=get(ZERO/"environment_info.json")["embedding"]
    assert all(fh(folder/k)==v for k,v in info["files"].items())
    torch.set_num_threads(4)
    m=SentenceTransformer(str(folder),device="cpu",local_files_only=True)
    m.eval()
    assert m.max_seq_length==info["max_sequence_length"]
    return m

def vectors(model,texts):
    import numpy as np,torch
    capacity=model.max_seq_length
    special=model.tokenizer.num_special_tokens_to_add(pair=False)
    limit=capacity-special
    keys=sorted(texts); jobs=[]; spec={}
    for k in keys:
        ids=model.tokenizer(texts[k],add_special_tokens=False,truncation=False)["input_ids"]
        chunks=[ids[i:i+limit] for i in range(0,len(ids),limit)] or [[]]
        assert [i for chunk in chunks for i in chunk]==ids
        spec[k]=dict(content_tokens=len(ids),token_ids_sha256=tag(ids),chunk_sizes=[len(c) for c in chunks])
        for ci,c in enumerate(chunks):
            toks=model.tokenizer.build_inputs_with_special_tokens(c)
            assert len(toks)<=capacity
            jobs.append((k,ci,toks))
    store=defaultdict(list)
    with torch.inference_mode():
        for i in range(0,len(jobs),16):
            batch=jobs[i:i+16]
            features=model.tokenizer.pad([dict(input_ids=j[2],attention_mask=[1]*len(j[2])) for j in batch],padding=True,return_tensors="pt")
            emb=model.forward(dict(features))["sentence_embedding"].detach().cpu().numpy()
            for (k,ci,_),row in zip(batch,emb,strict=True):
                assert abs(np.linalg.norm(row)-1)<1e-5
                store[k].append(row.astype(np.float64))
    out={}
    for k in keys:
        weights=[max(1,n) for n in spec[k]["chunk_sizes"]]
        v=np.average(np.stack(store[k]),axis=0,weights=weights)
        out[k]=(v/np.linalg.norm(v)).astype("<f4")
    return out,spec

def read_vectors(stage):
    import numpy as np
    meta=get(OUT/(stage+"_encoding.json"))
    b=gzip.decompress((OUT/(stage+"_vectors.f32.gz")).read_bytes())
    assert sha(b)==meta["vectors_sha256"]
    v=np.frombuffer(b,dtype="<f4").reshape(len(meta["keys"]),768)
    return dict(zip(meta["keys"],v,strict=True))

def build(stage):
    import numpy as np
    tic=time.perf_counter()
    assert stage in ("learning","test")
    ss=get(OUT/("decision_state_manifest.json" if stage=="learning" else "test_decision_states.json"))["states"]
    texts={k:text for s in ss.values() for text in parts(s) for k in [key(text)]}
    old=read_vectors("learning") if stage=="test" else {}
    m=backend()
    new,spec=vectors(m,{k:t for k,t in texts.items() if k not in old})
    keys=sorted(new)
    b=b"".join(new[k].tobytes() for k in keys)
    raw(OUT/(stage+"_vectors.f32.gz"),gzip.compress(b,mtime=0))
    mapping={t:[key(x) for x in parts(st)] for t,st in ss.items()}
    if stage=="test": mapping=dict(get(OUT/"learning_encoding.json")["components"],**mapping)
    all_ss=dict(get(OUT/"decision_state_manifest.json")["states"],**ss) if stage=="test" else ss
    # The D key includes the fixed initial and three ordered, visible action-feedback texts.
    ctx={t:dict(I=ks[0],D=tag(ks)) for t,ks in mapping.items()}
    train=set(get(OUT/"decision_state_manifest.json")["states"])
    vec={k:v.astype(np.float64) for k,v in dict(old,**new).items()};cache={}
    def sd(a,b):
        pair=tuple(sorted([a,b]))
        if pair not in cache:
            d=vec[a]-vec[b];cache[pair]=float(d@d)
        return cache[pair]
    ds={"I":defaultdict(dict),"D":defaultdict(dict)}
    for t,ks in mapping.items():
        for u in sorted(train):
            tt=mapping[u]
            i=sd(ks[0],tt[0]);ds["I"][ctx[t]["I"]][ctx[u]["I"]]=round(i,12)
            if all_ss[t]["reached"] and all_ss[u]["reached"]:
                assert len(ks)==len(tt)==4
                d=.5*i+.5*sum(sd(a,b) for a,b in zip(ks[1:],tt[1:],strict=True))/3
                ds["D"][ctx[t]["D"]][ctx[u]["D"]]=round(d,12)
    gz(OUT/(stage+"_geometry.json.gz"),dict(context=ctx,distances=ds))
    put(OUT/(stage+"_encoding.json"),dict(stage=stage,model_revision=get(ZERO/"environment_info.json")["embedding"]["revision"],capacity=m.max_seq_length,
        special_tokens=m.tokenizer.num_special_tokens_to_add(pair=False),device="CPU",keys=keys,reused_prior_texts=len(set(texts)&set(old)),tokens=spec,
        chunked_texts=sum(len(s["chunk_sizes"])>1 for s in spec.values()),components={t:mapping[t] for t in ss},
        vectors_sha256=sha(b),geometry_sha256=fh(OUT/(stage+"_geometry.json.gz")),seconds=time.perf_counter()-tic))

if __name__=="__main__":
    import sys
    build(sys.argv[1])
