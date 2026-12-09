"""Post-hoc between-cohort and within-visible-context descriptions; never passed to the policy."""
from collections import defaultdict
from statistics import mean
from io3 import OUT,csvout,put
from signals3 import corr,ranks


def investigate(truth):
    groups=defaultdict(lambda:defaultdict(list))
    repeated=defaultdict(list)
    for f in truth.f:
        groups[f["content_id"],f["slot"],f["companion_id"]][f["cohort"]].append(f["delta"])
        repeated[f["visible_sha256"],f["content_id"],f["slot"],f["companion_id"]].append(f)
    rows=[]
    for (h,s,c),uv in sorted(groups.items()):
        assert set(uv)=={"U","V"}
        r=dict(content=h,slot=s,companion=c)
        for k,x in sorted(uv.items()):
            r.update({k+"_games":len(x),k+"_mean_delta":mean(x),k+"_gains":x.count(1),k+"_losses":x.count(-1)})
        rows.append(r)
    csvout(OUT/"condition_shift.csv",rows)
    stats={}
    for s in (1,2):
        rr=[r for r in rows if r["slot"]==s]
        u=[r["U_mean_delta"] for r in rr]
        v=[r["V_mean_delta"] for r in rr]
        stats[str(s)]=dict(conditions=len(rr),spearman=corr(ranks(u),ranks(v)),opposite_sign=sum(a*b<0 for a,b in zip(u,v,strict=True)),
                           at_least_one_zero=sum(a*b==0 for a,b in zip(u,v,strict=True)))
    opposite=[[dict(target=f["target"],feedback_id=f["feedback_id"],content=f["content_id"],slot=f["slot"],delta=f["delta"],
                    matrix_csv_lines=f["matrix_csv_lines"]) for f in ff] for k,ff in sorted(repeated.items()) if {1,-1}<={r["delta"] for r in ff}]
    put(OUT/"condition_shift.json",dict(slots=stats,all_same_visible_opposite_sign_groups=opposite,
         notes="One point per identical content / slot / companion. Shared games across conditions preclude independent-condition significance tests."))
