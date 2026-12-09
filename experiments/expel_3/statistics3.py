"""Pair at the game level. Candidate cells are never substituted for independent games."""
from collections import Counter
import math
from statistics import mean
import numpy as np

from evaluate_offline import COST, MODES, STUDIES, targets_for
from io3 import OUT, put

CONTRASTS=(("G3F","G1"),("G3R","G1"),("G4F","G3F"),("G4R","G3R"),("G4F","G2"),("G4F","G2E"),
           ("G4R","G2E"),("G4R","G4F"),("G3R","G3F"),("G3F","G0"),("G4F","G0"),("G3R","G0"),
           ("G4R","G0"),("G4R","FULL"),("G3R","FULL"),("G1","G0"),("FULL","G0"))


def mcnemar(up,down):
    n=up+down
    return min(1.,2*sum(math.comb(n,j) for j in range(min(up,down)+1))/(2**n))


class Bootstrap:
    def __init__(self,keys):
        keys=list(keys)
        n=len(keys)
        groups=list(dict.fromkeys(keys))
        idx=np.array([groups.index(k) for k in keys])
        def draws(n):
            # Counts in each resample permit applying identical draws to all comparisons.
            a=np.random.default_rng(42).integers(n,size=(10000,n))
            c=np.zeros((10000,n),dtype=np.int16)
            np.add.at(c,(np.arange(10000)[:,None],a),1)
            return c.astype(np.float64)
        self.game=draws(n)*(100./n)
        weights=draws(len(groups))[:,idx]
        self.cluster=weights*(100./weights.sum(axis=1)[:,None])
        self.groups=len(groups)

    def pair(self,x,y,binary=True):
        d=np.array(x,dtype=float)-np.array(y,dtype=float)
        q=lambda w:np.percentile(w@d,[2.5,97.5]).tolist()
        up,down=int((d>0).sum()),int((d<0).sum())
        return dict(n=len(d),difference_pp=float(d.mean()*100),game95_pp=q(self.game),visible_cluster95_pp=q(self.cluster),
                    distinct_texts=self.groups,more_successful_games=up,less_successful_games=down,
                    mcnemar_exact=mcnemar(up,down) if binary else None,binary=binary)


def metrics(truth,rows):
    out={}
    for study in STUDIES:
        selected=[r for r in rows if study in targets_for(r["split"])]
        out[study]={}
        for scope in ("all","eligible"):
            rr=[r for r in selected if scope=="all" or r["eligible"]]
            results={}
            ts=sorted({r["target"] for r in rr})
            boot=Bootstrap([truth.v[t]["visible_sha256"] for t in ts])
            bymode={}
            for mode in MODES:
                teams={}
                for r in rr:
                    if r["mode"]==mode:
                        team=teams.setdefault(r["policy"],{})
                        assert r["target"] not in team
                        team[r["target"]]=r
                assert all(sorted(x)==ts for x in teams.values())
                teams={k:[m[t] for t in ts] for k,m in teams.items()}
                bymode[mode]=teams
                arms={}
                y={p:[r["success"] for r in rs] for p,rs in teams.items()}
                for p,rs in teams.items():
                    tot={k:sum(r[k] for r in rs) for k in COST}
                    diff={ref:{k:tot[k]-sum(r[k] for r in teams[ref]) for k in COST} for ref in ("G0","FULL")}
                    n=len(rs)
                    arms[p]=dict(wins=sum(y[p]),n=n,rate=mean(y[p]),net_vs_static=sum(r["delta"] for r in rs),
                        gains=sum(max(0,r["delta"]) for r in rs),losses=sum(max(0,-r["delta"]) for r in rs),
                        both_win=sum(r["success"] for r in rs if r["baseline_success"]),
                        both_fail=sum(1-r["success"] for r in rs if not r["baseline_success"]),
                        used=sum(r["used"] for r in rs),used_rate=mean(r["used"] for r in rs),
                        refused=sum(r["refused"] for r in rs),refused_rate=mean(r["refused"] for r in rs),
                        refused_rate_if_eligible=sum(r["refused"] for r in rs)/sum(r["eligible"] for r in rs) if any(r["eligible"] for r in rs) else None,
                        reasons=dict(Counter(r["action_reason"] for r in rs)),archived_cost=tot,cost_difference=diff)
                comparisons={f"{p}-{ref}":boot.pair(y[p],y[ref],"G2E" not in (p,ref)) for p,ref in CONTRASTS if p in y and ref in y}
                results[mode]=dict(arms=arms,paired=comparisons,diagnostic_upper_bound=truth.oracle(ts,mode))
            results["position_choice"]={f"{p}-joint-minus-{s}":boot.pair([r["success"] for r in bymode["joint"][p]],[r["success"] for r in bymode[s][p]])
                    for p in ("G3F","G3R","G4F","G4R") for s in ("1","2")}
            out[study][scope]=results
    put(OUT/"metrics_summary.json",dict(studies=out,primary="G4R at fixed slot 1",unit="target game",new_actor_calls=0,new_environment_attempts=0,
        interval="paired percentile bootstrap, 10000 resamples, seed 42; visible-text-cluster sensitivity; conditional on frozen predictions",
        inference="two-sided exact McNemar for binary policies; unadjusted diagnostic contrasts; no McNemar on fractional uniform expectation"))
    return out
