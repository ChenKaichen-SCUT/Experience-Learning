"""All intervals resample real games. Never treat a transition, state pair or branch as a game."""
from collections import defaultdict
from functools import lru_cache
import numpy as np

def credit(x):return 1. if x>0 else 0. if x<0 else .5
@lru_cache(maxsize=20)
def draws(n):return np.random.default_rng(42).integers(0,n,size=(10000,n))
def ci(by):
    a=np.array([by[g] for g in sorted(by)],dtype=float)
    if not len(a):return dict(games=0,mean=None,ci95=[None,None])
    return dict(games=len(a),mean=float(a.mean()),ci95=np.quantile(a[draws(len(a))].mean(axis=1),[.025,.975]).tolist())
def group(rows,fn):
    d=defaultdict(list)
    for r in rows:d[r["game_id"]].append(fn(r))
    return {k:float(np.mean(v)) for k,v in d.items()}
def difference(a,b):
    assert set(a)==set(b)
    return ci({k:a[k]-b[k] for k in a})
def ranks(rows,methods,delta_cols):
    rates={};res={}
    for m in methods:
        v=[r[m+"_credit"] for r in rows];rates[m]=group(rows,lambda r:r[m+"_credit"])
        res[m]=dict(correct=v.count(1.),ties=v.count(.5),wrong=v.count(0.),raw=float(np.mean(v)) if v else None,
                    game_equal=ci(rates[m]))
    return dict(pairs=len(rows),games=len({r["game_id"] for r in rows}),methods=res,
                differences={a+"-"+b:difference(rates[a],rates[b]) for a,b in delta_cols})
