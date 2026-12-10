"""Same visible-only generic prompt as ExpeL-10; one durable attempt per triggered point."""
from common11 import *
from candidate_generator import messages
def generate(model,folder,static,b,proposal,thoughts,parser,canon,n):
    msgs=messages(static,b,proposal,thoughts);body=folder/"response.json";rq=folder/"request.json";errors=sorted(folder.glob("error-*.json"));persisted=rq.exists() or body.exists() or bool(errors)
    if not persisted:
        try:model.generate(folder,msgs,actor=True,cold=True)
        except (RuntimeError,ValueError,OSError) as e:
            errors=sorted(folder.glob("error-*.json"))
            if not rq.exists():raise
            if not errors:put(folder/"unreceipted.json",dict(error=repr(e),response=None))
    req=get(rq);assert req["messages"]==msgs and req["max_tokens"]==-1 and req["cache_prompt"] is False
    if body.exists():receipt=get(body);fault=None
    elif errors:receipt=get(errors[0]);fault="candidate_technical_error"
    else:receipt=get(folder/"unreceipted.json") if (folder/"unreceipted.json").exists() else dict(error="interrupted request without response",response=None);fault="candidate_technical_error"
    assert receipt.get("request_sha256",tag(req))==tag(req)
    r=dict(request=req,request_sha256=tag(req),receipt=receipt,response_sha256=tag(receipt.get("response")),usable=False,reason=fault,parsed=None,dispatch=None)
    if fault:return r
    text=receipt["response"]["choices"][0]["message"]["content"]
    if not isinstance(text,str):r["reason"]="candidate_parse_failure";return r
    _,kind,other=parser(text.strip("\n").strip().replace("\n",""),n,False)
    if kind!="action" or not other.get("action","").strip():r["reason"]="candidate_parse_failure";return r
    a=other["action"];d=canon(a)[1];r.update(parsed=a,dispatch=d)
    if d==canon(proposal)[1]:r["reason"]="same_dispatched_command"
    else:r.update(usable=True,reason="valid_distinct")
    return r
