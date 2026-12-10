"""Adaptive decision hook. This module has no environment or model-specific vocabulary."""
import math,time
TRIGGER=.50;ALT_MAX_RISK=.50;MIN_REDUCTION=.20
def safe_score(score,b,a):
    tic=time.perf_counter()
    try:
        p=float(score(b,a))
        if not math.isfinite(p) or not 0<=p<=1:raise ValueError("nonfinite/out-of-range probability")
        return p,None,time.perf_counter()-tic
    except (ValueError,ArithmeticError,RuntimeError,OSError) as ex:
        return None,repr(ex),time.perf_counter()-tic
def choose(b,original_dispatch,score,generate):
    p0,err,t=safe_score(score,b,original_dispatch)
    r=dict(original_dispatched_action=original_dispatch,original_risk=p0,original_score_error=err,intervention_triggered=False,alternative=None,
        alternative_dispatched_action=None,alternative_risk=None,alternative_score_error=None,risk_reduction=None,replacement_accepted=False,
        final_dispatched_action=original_dispatch,decision_reason="original_risk_error" if err else "below_trigger",risk_scoring_seconds=t)
    if p0 is None or p0<TRIGGER:return r
    r["intervention_triggered"]=True
    try:alt=generate()
    except (ValueError,RuntimeError,ArithmeticError,OSError) as ex:alt=dict(usable=False,reason="candidate_technical_error",error=repr(ex),dispatch=None)
    r["alternative"]=alt;r["alternative_dispatched_action"]=alt.get("dispatch")
    if not alt.get("usable") or not alt.get("dispatch") or alt["dispatch"]==original_dispatch:
        r["decision_reason"]="same_dispatched_command" if alt.get("dispatch")==original_dispatch else alt.get("reason","candidate_parse_failure");return r
    p1,error,tm=safe_score(score,b,alt["dispatch"]);r.update(alternative_risk=p1,alternative_score_error=error,risk_scoring_seconds=t+tm)
    if p1 is None:r["decision_reason"]="alternative_risk_error";return r
    gap=p0-p1;r["risk_reduction"]=gap
    if p1>=ALT_MAX_RISK:r["decision_reason"]="alternative_risk_too_high"
    elif gap<MIN_REDUCTION:r["decision_reason"]="insufficient_reduction"
    else:r.update(replacement_accepted=True,final_dispatched_action=alt["dispatch"],decision_reason="replace")
    return r
