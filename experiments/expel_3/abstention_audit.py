"""Post-hoc attribution only: withhold the same number of uniformly chosen eligible prompts."""
from collections import Counter
from math import comb
from fractions import Fraction

from evaluate_offline import STUDIES,targets_for
from io3 import OUT,put


def fixed_rate(good,bad,flat,k,observed):
    # Withholding a harmful candidate gains one, withholding a helpful one loses one.
    n=good+bad+flat
    expected=Fraction(k*(bad-good),n)
    denominator=comb(n,k)
    tail=0
    total=0
    for a in range(min(bad,k)+1):
        for b in range(max(0,k-a-flat),min(good,k-a)+1):
            count=comb(bad,a)*comb(good,b)*comb(flat,k-a-b)
            total+=count
            if abs(a-b-expected)>=abs(observed-expected):
                tail+=count
    assert total==denominator
    return dict(eligible=n,withheld=k,observed_extra_wins=observed,random_withholding_expected_extra_wins=float(expected),
                observed_minus_random_wins=observed-float(expected),conditional_two_sided_probability=tail/denominator)


def audit(truth,preds):
    out={}
    for study in STUDIES[:4]:
        out[study]={}
        for mode in ("1","2"):
            ps=[p for p in preds if study in targets_for(p["split"]) and p["mode"]==mode and p["scores"]]
            out[study][mode]={}
            for arm in ("G3","G4"):
                dd=Counter()
                k=observed=0
                for p in ps:
                    h,s,_=p["actions"][arm+"F"]
                    f=truth.fi[p["t"],h,s]
                    dd[f["delta"]]+=1
                    if p["actions"][arm+"R"][0] is None:
                        k+=1
                        observed-=f["delta"]
                out[study][mode][arm]=fixed_rate(dd[1],dd[-1],dd[0],k,observed)
    put(OUT/"abstention_audit.json",dict(studies=out,interpretation="Post-hoc explanatory randomization conditional on observed forced outcomes and learned refusal count in each cohort. No new policy was trained or selected."))
