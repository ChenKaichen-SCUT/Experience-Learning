"""Generate a single alternative from frozen instructions and actually visible material."""
from common10 import *
PROMPT=("Given the task goal and the information actually observed, propose one different next action worth considering. "
        "Output only one candidate action. Do not assume an unconfirmed state.")
def messages(static,b,proposal,reasoning):
    return [dict(role="user",content=static),dict(role="user",content=PROMPT+"\n"+json.dumps(dict(state=b,original_proposal=proposal,current_reasoning=reasoning),ensure_ascii=False,sort_keys=True))]
def generate(model,folder,static,b,proposal,reasoning,parser,canon,n):
    msgs=messages(static,b,proposal,reasoning);key=tag(msgs);p=folder/key
    errors=sorted(p.glob("error-*.json"));hit=(p/"response.json").exists() or bool(errors)
    if not hit:
        try:model.generate(p,msgs,actor=True,cold=True)
        except (ValueError,RuntimeError):
            errors=sorted(p.glob("error-*.json"))
            if not errors:raise
    req=get(p/"request.json");assert req["messages"]==msgs and req["max_tokens"]==-1
    receipt=get(errors[0] if errors else p/"response.json");assert receipt["request_sha256"]==tag(req)
    row=dict(request=req,receipt=receipt,request_id=tag(req),cache_hit=hit,usable=False,parsed=None,dispatch=None,reason=None)
    if errors:row["reason"]="candidate_technical_error";return row
    raw=receipt["response"]["choices"][0]["message"]["content"]
    text=raw.strip("\n").strip().replace("\n","");msg,kind,other=parser(text,n,False)
    if kind!="action" or not other.get("action","").strip():row["reason"]="candidate_parse_failure";return row
    chosen=other["action"];_,dis=canon(chosen);row.update(parsed=chosen,dispatch=dis)
    if dis==canon(proposal)[1]:row["reason"]="same_dispatched_command";return row
    row.update(usable=True,reason="valid_distinct");return row

