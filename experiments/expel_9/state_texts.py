"""Build strictly state-only inputs; encode missing texts in reproducible full-token batches."""
import gzip
import time
from common9 import *

FIELDS=("goal","opening","latest","history")
def texts(b):
    h=b["executed_history"]
    assert b["latest_observation"]==(h[-1]["visible_observation"] if h else b["initial_observation"])
    return dict(goal=b["task"],opening=b["initial_observation"],latest=b["latest_observation"],
        history="\n".join(f"Step {q['step']}\nAction: {q['dispatched_command']}\nObservation: {q['visible_observation']}" for q in h) or None)

def prepare():
    tic=time.perf_counter(); old={r["key"] for r in lines(E7/"embeddings/inputs/texts.jsonl.gz")}
    new={};used=set();group={c:[] for c in "UVN"}
    for n in lines(OUT/"progress_graph.jsonl.gz"):
        fs={}
        for f,txt in texts(n["before_state"]).items():
            k=th(txt) if txt is not None else None;fs[f]=k
            if k:
                used.add(k)
                if k not in old:assert new.setdefault(k,txt)==txt
        group[n["t"][0]].append(dict(state_id=n["state_id"],game_id=n["game_id"],depth=n["depth"],text=fs))
    for c,rs in group.items():gzrows(OUT/"state_features"/(c+".jsonl.gz"),sorted(rs,key=lambda r:r["state_id"]))
    gzrows(OUT/"embedding/new_texts.jsonl.gz",[dict(key=k,text=new[k]) for k in sorted(new)])
    put(OUT/"embedding/plan.json",dict(fields=list(FIELDS),unique_texts=len(used),reused_e7_input_keys=len(used&old),
        missing=len(new),shard_size=128,shards=(len(new)+127)//128,old_manifest=fh(E7/"embeddings/inputs/manifest.json"),
        missing_text_digest=fh(OUT/"embedding/new_texts.jsonl.gz"),native_revision=get(E7/"feature_config.json")["revision"]))
    return time.perf_counter()-tic

def native(first,end):
    import numpy as np
    tic=time.perf_counter();sys.path.extend(c7.envpaths());from state_context_encoder import backend,vectors
    plan=get(OUT/"embedding/plan.json");p=OUT/"embedding/new_texts.jsonl.gz";assert fh(p)==plan["missing_text_digest"]
    ls=lines(p);m=backend()
    for j in range(first,min(end,plan["shards"])):
        tick=time.perf_counter();rows=ls[j*128:(j+1)*128];stem=f"part-{j:04}";blob=OUT/"embedding"/(stem+".f32.gz");mf=OUT/"embedding"/(stem+".json")
        if mf.exists() and blob.exists():
            o=get(mf);assert o["keys"]==[r["key"] for r in rows] and o["sha256"]==fh(blob);continue
        vec,meta=vectors(m,{r["key"]:r["text"] for r in rows});ks=[r["key"] for r in rows]
        raw(blob,gzip.compress(np.stack([vec[k] for k in ks]).astype("<f4").tobytes(),compresslevel=5,mtime=0))
        put(mf,dict(keys=ks,metadata=[meta[k] for k in ks],sha256=fh(blob),seconds=time.perf_counter()-tick))
        print("Native state-text shard",j+1,"/",plan["shards"],flush=True)
    print("Native worker seconds",time.perf_counter()-tic,flush=True)

def seal():
    plan=get(OUT/"embedding/plan.json");allkeys=[];parts={};nchunks=longest=segmented=0;seconds=0.
    for j in range(plan["shards"]):
        stem=f"part-{j:04}";q=get(OUT/"embedding"/(stem+".json"));assert q["sha256"]==fh(OUT/"embedding"/(stem+".f32.gz"))
        allkeys.extend(q["keys"]);seconds+=q["seconds"]
        for r in q["metadata"]:
            sizes=r["chunk_sizes"];assert sum(sizes)==r["content_tokens"] and max(sizes)<=382
            nchunks+=len(sizes);segmented+=len(sizes)>1;longest=max(longest,sum(sizes))
        parts[stem]=dict(metadata=fh(OUT/"embedding"/(stem+".json")),vectors=q["sha256"])
    assert allkeys==[r["key"] for r in lines(OUT/"embedding/new_texts.jsonl.gz")]
    put(OUT/"embedding/manifest.json",dict(**plan,parts=parts,segments=nchunks,segmented=segmented,longest_content_tokens=longest,
        sum_native_shard_seconds=seconds,encoding="Frozen original CPU MPNet; all native content tokens, native pooling, length-weighted across chunks."))
if __name__=="__main__":
    if sys.argv[1]=="prepare":put(OUT/"costs/state_texts.json",dict(seconds=prepare()))
    elif sys.argv[1]=="seal":seal()
    else:native(int(sys.argv[1]),int(sys.argv[2]))
