"""Standalone standard-library predictor. Single isolated invocation, stdin -> stdout."""
from collections import defaultdict
import hashlib
import json
import math
import random
import statistics
import sys


def entropy(*parts):
    return int.from_bytes(hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(",",":")).encode()).digest(),"big")


def choice(all_scores,field,abstain):
    if not all_scores:
        return [None,None,"empty"]
    known=[x for x in all_scores if x[field] is not None]
    if not known:
        if abstain:
            return [None,None,"unsupported"]
        z=min(all_scores,key=lambda z:(z["native"],z["h"],z["s"]))
        return [z["h"],z["s"],"unknown_g1"]
    best=min(known,key=lambda x:(-x[field],x["h"],x["s"]))
    if abstain and best[field]<=0:
        return [None,None,"nonpositive"]
    return [best["h"],best["s"],"selected"]


def select(p):
    assert set(p)=={"train","queries","learn_context","distance"}
    train,ctx=p["train"],p["learn_context"]
    assert list(sorted(ctx))==sorted(ctx.keys()) and len({v["id"] for v in train})==len(train)
    idx=defaultdict(list)
    for v in train:
        assert set(v)=={"id","t","h","s","c","d"} and v["t"] in ctx and v["d"] in (-1,0,1)
        idx[v["h"],v["s"],v["c"]].append(v)
    distances=p["distance"]
    keys=sorted(set(ctx.values()))
    positive=[d for i,k in enumerate(keys) for b in keys[i+1:] if (d:=distances[k][b])>0]
    bw=statistics.median(positive) if positive else None
    evidence={}
    evidence_name={}
    for key,rr in sorted(idx.items()):
        h,s,c=key
        name=f"{h}/{s}/{c}"
        evidence_name[key]=name
        evidence[name]=[v["id"] for v in rr]
    predictions=[]
    for t,q in sorted(p["queries"].items()):
        assert set(q)=={"v","candidates","companions"} and t not in ctx and q["v"] not in keys
        all_scores=[]
        candidates=q["candidates"]
        for h in candidates:
            assert set(h)=={"content","distance","document_rank","non_shortest"}
        assert len({v["content"] for v in candidates})==len(candidates)
        for s,companion in enumerate(q["companions"],1):
            scores=[]
            for h in candidates:
                content=h["content"]
                key=content,s,companion
                rr=idx.get(key,[])
                ds=[distances[q["v"]][ctx[v["t"]]] for v in rr]
                w=[math.exp(-d/bw) if bw is not None else 1. for d in ds]
                sw=math.fsum(w)
                glob=round(sum(v["d"] for v in rr)/len(rr),12) if rr else None
                local=round(math.fsum(a*v["d"] for a,v in zip(w,rr,strict=True))/sw,12) if rr else None
                scores.append(dict(h=content,s=s,n=len(rr),support=evidence_name.get(key),
                    native=[h["distance"],h["document_rank"],h["non_shortest"]],g=glob,k=local,
                    ess=round(sw**2/math.fsum(a*a for a in w),8) if rr else None,
                    nearest_id=rr[min(range(len(ds)),key=lambda i:(ds[i],rr[i]["id"]))]["id"] if rr else None,
                    nearest_d=min(ds) if ds else None))
            all_scores.extend(scores)
            acts={"G0":[None,None,"static"]}
            if scores:
                best=min(scores,key=lambda z:(z["native"],z["h"]))
                # A native shortest attempt is present for the winning document.
                assert best["native"][2]==0
                rand=random.Random(entropy(42,q["v"])).choice(sorted(x["h"] for x in scores))
                acts.update(G1=[best["h"],s,"selected"],G2=[rand,s,"selected"])
            else:
                acts.update(G1=[None,None,"empty"],G2=[None,None,"empty"])
            for m,f in (("G3","g"),("G4","k")):
                for ok,suffix in ((False,"F"),(True,"R")):
                    acts[m+suffix]=choice(scores,f,ok)
            predictions.append(dict(t=t,mode=str(s),scores=scores,actions=acts))
        acts={}
        for m,f in (("G3","g"),("G4","k")):
            for ok,suffix in ((False,"F"),(True,"R")):
                acts[m+suffix]=choice(all_scores,f,ok)
        predictions.append(dict(t=t,mode="joint",actions=acts))
    return dict(bandwidth=bw,positive_train_distances=len(positive),support=evidence,predictions=predictions)


def disallow(event,args):
    if event=="open" or event.startswith(("socket.","subprocess.","os.system","os.spawn","os.exec","ctypes.")):
        raise PermissionError("No file, network or child process access during prediction: "+event)


if __name__=="__main__":
    sys.addaudithook(disallow)
    packet=json.load(sys.stdin)
    result=select(packet)
    json.dump(result,sys.stdout,ensure_ascii=True,allow_nan=False,separators=(",",":"))
