"""Descriptive outcome-blind-field wording and review fallback audit after the paths closed.
No outputs here were available to the policy. This does not change the stored bank or rankings.
"""
import re
from common6 import *
from native_adapter import canon_function,portable_parser
BRANCH=re.compile(r"\b(?:success(?:ful)?|fail(?:ed|ure)|winning|losing)\s+(?:branch|path|trajectory|outcome)\b",re.I)
def build():
    bank=jl(OUT/"decision_experience_bank.jsonl");queries=[];fallback=[]
    for e in bank:
        a=e["inference"]
        if not a:continue
        for col,parts in (("decision_problem",[a["decision_problem"]]),("observable_conditions",a["observable_conditions"])):
            for i,x in enumerate(parts):
                if BRANCH.search(x):queries.append(dict(experience_id=e["experience_id"],field=col,index=i,text=x))
    w=get(OUT/"native_adapter_witness.json");parser=portable_parser(w);canon=canon_function(w)
    difs={d["t"]:d for d in jl(OUT/"first_divergences.jsonl")}
    for arm in "BC":
        for p in sorted((OUT/"episodes"/arm).glob("*.json.gz")):
            z=ungz(p);t=z["t"];fd=difs[t]
            for r in z["reviews"]:
                if r["decision"]["reason_code"]!="unprovided_reference":continue
                q=r["decision"]["parsed_review"];act=q["action"].strip();wire=act if act.startswith(">") else "> "+act
                _,kind,other=parser(wire,r["step"],False)
                suggested=canon(other["action"])[1] if kind=="action" else None
                first=fd["kind"]=="different_dispatch" and fd["shared_steps"]+1==r["step"]
                fallback.append(dict(t=t,arm=arm,step=r["step"],ABC=fd["ABC"],first_BC_divergence=first,raw_ids=q["used_experience_ids"],raw_decision=q["decision"],raw_action=q["action"],suggested_wire=suggested,actual_wire=r["final_dispatch_spelling"],different_spelling=q["decision"]=="replace" and suggested!=r["final_dispatch_spelling"]))
    return dict(explicit_branch_phrase_pattern=BRANCH.pattern,fields_with_explicit_branch_phrases=queries,distinct_experiences_with_explicit_phrases=len({q["experience_id"] for q in queries}),unprovided_reference_fallbacks=fallback)
if __name__=="__main__":put(OUT/"posthoc_audit.json",build())
