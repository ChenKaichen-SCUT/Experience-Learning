"""Isolated predictor, one test fold/request at a time. No I/O after interpreter initialization."""
import json
import math
import statistics
import sys
from collections import defaultdict

CATEGORIES=("gain","loss","both_win","both_fail")


def kernel_band(contexts,D):
    ks=sorted(set(contexts))
    ds=[d for i,k in enumerate(ks) for j in ks[i+1:] if (d:=D[k][j])>0]
    return statistics.median(ds) if ds else None


def action(scores,optional):
    if not scores: return [None,"empty"]
    known=[z for z in scores if z["utility"] is not None]
    if not known:
        return [None,"unknown"] if optional else [min(scores,key=lambda z:(z["native"],z["h"]))["h"],"unknown_g1"]
    best=min(known,key=lambda z:(-z["utility"],z["h"]))
    if optional and best["utility"]<=0: return [None,"nonpositive"]
    return [best["h"],"history"]


def go(packet):
    assert set(packet)=={"train","context","queries","distances","methods","train_contexts"}
    train=packet["train"]
    lookup=defaultdict(list)
    for f in train:
        assert set(f)=={"id","t","h","slot","comp","label"} and f["label"] in CATEGORIES and f["t"] in packet["context"]
        lookup[f["h"],f["slot"],f["comp"]].append(f)
    c=packet["context"]; Ds=packet["distances"]
    bws={v:kernel_band([c[t][v] for t in packet["train_contexts"]],D) for v,D in Ds.items()}
    predictions=[]
    for q in packet["queries"]:
        assert set(q)=={"t","slot","comp","ctx","candidates","live"} and q["t"] not in c
        methods={}
        for name,view,kind,k in packet["methods"]:
            scores=[]
            for h,native in (q["candidates"] if q["live"] else []):
                pool=lookup.get((h,q["slot"],q["comp"]),[])
                data=sorted([(Ds[view][q["ctx"][view]][c[r["t"]][view]],r["id"],r["label"]) for r in pool],key=lambda z:(z[0],z[1]))
                used=data[:k] if kind=="local" else data
                bw=bws[view]
                # Subtracting a constant exponent preserves normalized weights and avoids underflow.
                wd=[math.exp(-(z[0]-used[0][0])/bw) if kind=="kernel" and bw else 1. for z in used]
                sw=math.fsum(wd)
                prob=[math.fsum(w for w,r in zip(wd,used,strict=True) if r[2]==y)/sw for y in CATEGORIES] if used else None
                boundary=used[-1][0] if used else None
                scores.append(dict(h=h,native=native,support_count=len(pool),feedback_ids=[z[1] for z in used],
                    neighbor_distances=[z[0] for z in used],available_tied_at_boundary=sum(z[0]==boundary for z in data),
                    used_tied_at_boundary=sum(z[0]==boundary for z in used),ess=round(sw**2/math.fsum(w*w for w in wd),10) if sw else None,
                    p=prob,utility=round(prob[0]-prob[1],12) if prob else None))
            methods[name]=dict(scores=scores,F=action(scores,False),R=action(scores,True))
        predictions.append(dict(t=q["t"],slot=q["slot"],live=q["live"],methods=methods))
    return dict(categories=CATEGORIES,bandwidth=bws,predictions=predictions)


def guard(e,a):
    if e=="open" or e.startswith(("socket.","subprocess.","os.system","os.spawn","os.exec","ctypes.")):
        raise PermissionError(e)


if __name__=="__main__":
    sys.addaudithook(guard)
    json.dump(go(json.load(sys.stdin)),sys.stdout,ensure_ascii=True,allow_nan=False,separators=(",",":"))
