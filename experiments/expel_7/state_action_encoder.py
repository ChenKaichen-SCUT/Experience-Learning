"""Frozen, fieldwise native embedding. No game-specific vocabulary or state machine."""
from common7 import *
import math
MODES=("M0","M1","M2")
BLOCKS=dict(M0=("task","opening","candidate"),M1=("task","opening","candidate","latest"),M2=("task","opening","candidate","latest","history","repeat_feedback"))
NUM=dict(M0=("step",),M1=("step",),M2=("step","past_count","repeat_distance"))
def command(s):return " ".join(s.casefold().split())
def spec(b,a):
    history=b["executed_history"];cmd=a["dispatched_command"];n=len(history)+1;matches=[q for q in history if command(q["dispatched_command"])==command(cmd)]
    hist="\n".join(f"Step {q['step']}\nAction: {q['dispatched_command']}\nObservation: {q['visible_observation']}" for q in history)
    return dict(task=b["task"],opening=b["initial_observation"],candidate=cmd,latest=b["latest_observation"],history=hist or None,repeat_feedback=matches[-1]["visible_observation"] if matches else None),dict(step=n,past_count=len(matches),repeat_distance=n-matches[-1]["step"] if matches else 0)
def inputs():
    texts={};refs={}
    for c in "UVN":
        arr=[]
        for q in lines(OUT/"inputs"/(c+".jsonl.gz")):
            d,nums=spec(q["before"],q["action"]);ts={}
            for k,s in d.items():
                if s is None:ts[k]=None
                else:
                    h=th(s);assert texts.setdefault(h,s)==s;ts[k]=h
            arr.append(dict(input_id=q["input_id"],game_id=q["game_id"],text=ts,numeric=nums))
        refs[c]=arr
    return texts,refs
def targettexts(cs):
    return {th(y["visible"]):y["visible"] for c in cs for y in lines(OUT/"labels"/(c+".jsonl.gz"))}
def configuration():
    return dict(seed=42,model="all-mpnet-base-v2",revision=get(E[0]/"environment_info.json")["embedding"]["revision"],device="cpu",dims=768,capacity=384,content_per_segment=382,
        segmentation="Consecutive nonoverlapping content-token windows, add native specials; length-weighted mean of normalized MPNet vectors then L2 normalize. Learned order can be lost by pooling.",
        field_blocks=BLOCKS,numeric=NUM,missing_text="all-zero vector",history_format="Step n, action, visible observation in original order, one full history per candidate state",training_only_numeric_scaling=True,
        seed_for_width=42,width_sample_pairs=20000,nystroem_max=512,logistic_C=1,ridge_alpha=1,threshold=.5)
def storage(stage):return OUT/"embeddings"/stage
def encode(stage):
    import numpy as np
    sys.path.extend(envpaths());from state_context_encoder import backend,vectors
    tic=time.perf_counter();folder=storage(stage);folder.mkdir(parents=True,exist_ok=True)
    if stage=="inputs":
        ts,rs=inputs()
        for c,arr in rs.items():gzrows(OUT/"features"/(c+".jsonl.gz"),arr)
    elif stage=="N_feedback":
        assert (OUT/"prediction_freeze.json").exists()
        ts=targettexts("N")
    else:
        assert stage in ("fit_UV_N","fit_U_V","fit_V_U")
        ts={th(y["visible"]):y["visible"] for y in lines(OUT/"training"/(stage[4:]+".jsonl.gz"))}
    keys=sorted(ts);model=backend();entries=[];shards=[];specs=[];found=0
    # Stable batches, content-addressed checkpoint fingerprints. No sampling or truncation.
    for j in range(0,len(keys),256):
        ks=keys[j:j+256];part=f"part-{j//256:04}.f32.gz";p=folder/part;q=WORK/"encoder_parts"/stage/(part+".json")
        if q.exists() and p.exists():
            ck=get(q);assert ck["keys"]==ks and ck["sha256"]==fh(p);meta=ck["metadata"]
        else:
            vs,meta=vectors(model,{k:ts[k] for k in ks});data=np.stack([vs[k] for k in ks]).astype("<f4").tobytes();raw(p,gzip.compress(data,compresslevel=4,mtime=0));put(q,dict(keys=ks,metadata=meta,sha256=fh(p)))
        for i,k in enumerate(ks):entries.append(dict(key=k,shard=part,row=i,**meta[k]))
        shards.append(dict(file=part,rows=len(ks),sha256=fh(p)));found+=sum(len(meta[k]["chunk_sizes"])>1 for k in ks)
        if j%1024==0 or j+256>=len(keys):print(stage,min(j+256,len(keys)),"/",len(keys),flush=True)
    gzrows(folder/"texts.jsonl.gz",entries);put(folder/"manifest.json",dict(stage=stage,count=len(keys),chunks=sum(len(z["chunk_sizes"]) for z in entries),chunked=found,shards=shards,metadata=fh(folder/"texts.jsonl.gz"),revision=configuration()["revision"],seconds=time.perf_counter()-tic))
def vectors_from(stage,check=True):
    import numpy as np
    folder=storage(stage);m=get(folder/"manifest.json");lookup={};spec=lines(folder/"texts.jsonl.gz")
    for sh in m["shards"]:
        p=folder/sh["file"]
        if check:assert fh(p)==sh["sha256"]
        arr=np.frombuffer(gzip.decompress(p.read_bytes()),dtype="<f4").reshape(sh["rows"],768)
        for v in spec[len(lookup):len(lookup)+len(arr)]:
            assert v["shard"]==sh["file"];lookup[v["key"]]=arr[v["row"]]
    assert len(lookup)==m["count"];return lookup
if __name__=="__main__":encode(sys.argv[1])
