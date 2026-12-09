"""Same protocol in both arms. The only model input that differs by policy is the experience array."""
import json
from common6 import prompt,req,json_obj
SCHEMA={"decision","action","used_experience_ids","reason"}
def evidence_view(e):
    return dict(experience_id=e["experience_id"],status=e["status"],model_inference=e["inference"],observed_facts=e["observed_facts"])
def request(ctx,manual,static,hist):
    body=dict(current_decision=ctx,original_P1_manual=manual,original_static_demonstrations=static,historical_decision_evidence=[evidence_view(e) for e in hist])
    return req([dict(role="user",content=prompt("review_prompt.txt")+"\n\n"+json.dumps(body,ensure_ascii=False,separators=(",",":")))])
def decide(call,proposal,eligible,parser,step):
    v=None if call["fault"] else json_obj(call["model_output"])
    def hold(reason):return dict(final_action=proposal,replace=False,reason_code=reason,parsed_review=v,cited_ids=[])
    if call["fault"]:return hold(call["fault"])
    if v is None:return hold("invalid_json")
    if set(v)!=SCHEMA or v["decision"] not in ("keep","replace") or not isinstance(v["reason"],str) or not isinstance(v["action"],str) or not isinstance(v["used_experience_ids"],list):return hold("invalid_schema")
    ids=v["used_experience_ids"]
    if any(not isinstance(i,str) or i not in eligible for i in ids):return hold("unprovided_reference")
    if v["decision"]=="keep":return dict(final_action=proposal,replace=False,reason_code="keep",parsed_review=v,cited_ids=ids)
    s=v["action"].strip()
    if not s or "\n" in s or "\r" in s:return hold("invalid_replacement")
    # The JSON string occupies the same action slot as a native line with its neutral ReAct marker.
    wire=s if s.startswith(">") else "> "+s
    msg,kind,other=parser(wire,step,False)
    if kind!="action" or not other.get("action","").strip():return hold("invalid_replacement")
    return dict(final_action=other["action"],replace=(other["action"]!=proposal),reason_code="replace" if other["action"]!=proposal else "same_command",parsed_review=v,cited_ids=ids)
