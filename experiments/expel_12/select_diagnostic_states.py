"""Custodian only. Separately export a visible-only generation packet."""
from common12 import *
from continuation_policy import visible
def build():
    parse,canon=commands();m=get(E[11]/"outcome_freeze.json")["files"]
    gs=get(E[11]/"new_game_manifest.json")["games"];frozen=[];packets=[];selected={k:[] for k in GROUPS};nt=0
    for g in gs:
        t=g["task_id"];a,b=archive(t),archive(t,"B")
        assert all(fh(p)==m[rel(p)] for p in [oldpath(t),oldpath(t,"B")])
        if a["success"] or b["success"] or any(d["replacement_accepted"] for d in b["decisions"]):continue
        triggers=[d["decision_step"] for d in b["decisions"] if d["intervention_triggered"]]
        group="first_high" if triggers else "never_high";selected[group].append(t)
        if not triggers:nt+=int(not any(feedback(s) for s in a["trajectory"]))
        n=triggers[0] if triggers else 4
        pre=a["trajectory"][:n-1];s=a["trajectory"][n-1];d=b["decisions"][n-1]
        assert [plain(x) for x in pre]==[plain(x) for x in b["trajectory"][:n-1]]
        assert a["initial"]==b["initial"] and tag(a["initial"])==g["reset_sha256"]
        assert all(not x["environment"]["done"] and not x["repeated_official_action"] for x in pre)
        before=visible(a["initial"],pre);assert d["visible_state_before"]==before and th(before["initial_observation"])==g["opening_sha256"]
        cs=a["base_calls"][:s["model_call_indices"][-1]]
        assert cs==b["base_calls"][:len(cs)]
        stepcalls=[cs[i-1] for i in s["model_call_indices"]];thoughts=[];p="N/A"
        for c in stepcalls:
            txt=c["response"]["choices"][0]["message"]["content"].strip().replace("\n","")
            mm,k,other=parse(txt,n,False);assert (mm.content,k)==(c["parsed_message"],c["parsed_type"])
            if k=="thought":thoughts.append(mm.content)
            else:p=other["action"]
        assert p==d["original_action"] and canon(p)[1]==s["dispatched"]==d["original_dispatched_action"]
        packet=dict(static=a["first_base_prompt"],state=before,original_proposal=p,current_reasoning=thoughts)
        h=chain(g["game_id"],g["reset_sha256"],pre);parent=tag([g["game_id"],g["reset_sha256"],h,tag(before)])
        frozen.append(dict(t=t,group=group,game_id=g["game_id"],split=g["split"],opening_sha256=g["opening_sha256"],decision_step=n,reset_sha256=g["reset_sha256"],prefix_hash=h,parent=parent,visible_sha256=tag(before),packet_sha256=tag(packet),base_request_sha256=[tag(c["request"]) for c in cs],base_response_sha256=[tag(c["response"]) for c in cs],staged_before_dispatch_sha256=d["original_staged_history_sha256"],old_original_risk=d["original_risk"],source_A=rel(oldpath(t)),source_B=rel(oldpath(t,"B"))))
        packets.append(dict(t=t,packet=packet))
    assert {k:sorted(v) for k,v in selected.items()}==GROUPS and nt==5
    return dict(states=sorted(frozen,key=lambda q:q["t"]),groups=GROUPS,never_high_without_any_explicit_no_effect=nt,source_result_seal=fh(E[11]/"outcome_freeze.json")),sorted(packets,key=lambda q:q["t"])
if __name__=="__main__":
    m,p=build();locked(OUT/"diagnostic_state_manifest.json",m);gzrows(OUT/"generation_inputs.jsonl.gz",p)
