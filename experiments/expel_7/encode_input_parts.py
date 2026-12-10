"""Optional parallel shard precomputation for the same fixed CPU encoder and identical batches."""
import argparse
from common7 import *
from state_action_encoder import inputs,storage
def publish(p,b):
    p.parent.mkdir(exist_ok=True,parents=True);q=p.with_name(p.name+f".{os.getpid()}.part");q.write_bytes(b)
    try:os.link(q,p)
    except FileExistsError:assert fh(p)==sha(b),p
    finally:q.unlink()
def main():
    import numpy as np
    sys.path.extend(envpaths());from state_context_encoder import backend,vectors
    pa=argparse.ArgumentParser();pa.add_argument("first",type=int);pa.add_argument("end",type=int);args=pa.parse_args()
    ts,_=inputs();keys=sorted(ts);m=backend();tic=time.perf_counter();count=0;folder=storage("inputs")
    for i in range(args.first,min(args.end,(len(keys)+255)//256)):
        ks=keys[256*i:256*i+256];part=f"part-{i:04}.f32.gz";p=folder/part;q=WORK/"encoder_parts/inputs"/(part+".json")
        if p.exists() and q.exists():continue
        vs,meta=vectors(m,{k:ts[k] for k in ks});b=gzip.compress(np.stack([vs[k] for k in ks]).astype("<f4").tobytes(),compresslevel=4,mtime=0)
        publish(p,b);record=dict(keys=ks,metadata=meta,sha256=sha(b));publish(q,(json.dumps(record,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode());count+=len(ks)
        if i%4==0:print("ready",i,count,flush=True)
    put(WORK/f"parallel_{args.first}_{args.end}.json",dict(assigned=[args.first,args.end],encoded=count,seconds=time.perf_counter()-tic))
if __name__=="__main__":main()
