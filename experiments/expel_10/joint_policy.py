"""Generic two-action rule; no task-specific vocabulary, hidden answers or feedback."""
import numpy as np
def features(e,p):
    return [p["p_no_effect"]-e["p_no_effect"],p["progress_score"]-e["progress_score"],(p["p_no_effect"]+e["p_no_effect"])/2]
def decide(scores,model):
    assert len(scores)==2
    x,y=scores
    if x["p_no_effect"]==y["p_no_effect"] or x["progress_score"]==y["progress_score"]:
        return dict(E=0,P=0,J=0,prefer_P=None,features=None,reason="tie_keep_original")
    e=int(y["p_no_effect"]<x["p_no_effect"]);p=int(y["progress_score"]>x["progress_score"])
    if p==e:return dict(E=e,P=p,J=e,prefer_P=None,features=None,reason="agreement")
    v=features(scores[e],scores[p]);z=(np.array(v)-model["mu"])/model["sd"]
    prob=float(1/(1+np.exp(-(z@model["coef"]+float(model["bias"])))))
    return dict(E=e,P=p,J=p if prob>.5 else e,prefer_P=prob,features=v,reason="arbiter")

