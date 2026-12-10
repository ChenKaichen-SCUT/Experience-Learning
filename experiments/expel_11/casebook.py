"""Read-only case selection on sealed paths with a deterministic identity hash."""
from common11 import *
def select():
    games=csvrows(OUT/"task_comparison.csv");by={r["t"]:r for r in lines(OUT/"first_divergence_evidence.jsonl")};trace={}
    for q in stream(OUT/"decision_trace.jsonl.gz"):trace.setdefault((q["t"],q["arm"]),[]).append(q)
    correct=lambda d:d["executed_risk"] is not None and int(d["executed_risk"]>=.5)==d["actual_no_effect_label"]
    pools=dict(rescue=[r for r in games if (r["A_won"],r["B_won"])==("0","1")],harm=[r for r in games if (r["A_won"],r["B_won"])==("1","0")],
        risk_correct_but_B_failed=[r for r in games if r["B_won"]=="0" and any(correct(q) for q in trace[r["t"],"B"])])
    out={}
    for name,rs in pools.items():
        if not rs:out[name]=dict(eligible=0,example=None);continue
        row=min(rs,key=lambda r:tag([42,name,r["game_id"]]));t=row["t"];first=by[t];bs=trace[t,"B"]
        i=(first["step"]-1 if first["diverged"] else next((i for i,q in enumerate(bs) if correct(q)),0))
        br=bs[i];arr={k:unz(OUT/"episodes"/k/(t+".json.gz")) for k in "AB"}
        def view(z):return [dict(step=s["step"],actual_command=s["dispatched"],feedback=s["actor_feedback"],raw=s["environment"]["observation"],won=s["environment"]["won"]) for s in z["trajectory"][i:]]
        out[name]=dict(eligible=len(rs),example=dict(t=t,game_id=row["game_id"],task=row,first_matched_divergence=first,
            inspected_B_step=br["decision_step"],state_before=br["visible_state_before"],scores=dict(original=br["original_risk"],alternative=br["alternative_risk"]),reason=br["decision_reason"],
            correctly_classified_B_steps=[q["decision_step"] for q in bs if correct(q)],A_observed_tail=view(arr["A"]),B_observed_tail=view(arr["B"]),
            B_all_replacements=[dict(step=q["decision_step"],original=q["original_dispatched_action"],alternative=q["alternative_dispatched_action"],p0=q["original_risk"],p1=q["alternative_risk"],actual=q["actual_environment_feedback"]) for q in bs if q["replacement_accepted"]]))
    return out
if __name__=="__main__":put(OUT/"casebook.json",select())
