"""Post-outcome evidence for the first actual B/C divergence. Never imported by either actor."""
from common6 import *
def build():
    bank={v["experience_id"]:v for v in jl(OUT/"decision_experience_bank.jsonl")}
    difs=jl(OUT/"first_divergences.jsonl");out=[]
    for d in difs:
        if d["kind"]!="different_dispatch":continue
        t=d["t"];i=d["shared_steps"];rec=dict(t=t,ABC=d["ABC"],step=i+1,common_reset=d["common_raw_reset"],same_non_evidence_input=d["identical_review_input_excluding_evidence"],shared=d["shared_execution"])
        for arm in "BC":
            z=ungz(OUT/"episodes"/arm/(t+".json.gz"));r=z["reviews"][i];s=z["trajectory"][i];e=r["decision"];pr=e.get("parsed_review")
            rec[arm]=dict(task=r["state"]["current_task"],observation=r["state"]["current_visible_state"],thoughts=r["state"]["current_reasoning"],
                proposal=r["state"]["proposed_action"],decision=e["reason_code"],changed_dispatch=r["changed_action"],dispatched=s["dispatched"],
                review_reason=pr.get("reason") if isinstance(pr,dict) else None,cited=e["cited_ids"],retrieved=r["retrieved_ids"],immediate_visible_feedback=s["actor_feedback"],
                raw_receipt=s["environment"],outcome=z["success"],ending=z["termination_reason"],steps=len(z["trajectory"]))
        rec["candidate_experiences"]=[dict(id=h,source=bank[h]["contrast_id"],problem=(bank[h]["inference"] or {}).get("decision_problem"),
            conditions=(bank[h]["inference"] or {}).get("observable_conditions"),lesson=(bank[h]["inference"] or {}).get("decision_lesson"),
            limits=(bank[h]["inference"] or {}).get("applicability_limits"),uncertainties=(bank[h]["inference"] or {}).get("uncertainties"),facts=bank[h]["observed_facts"]) for h in rec["C"]["retrieved"]]
        out.append(rec)
    return out
if __name__=="__main__":dumpjl(OUT/"first_decision_evidence.jsonl",build())
