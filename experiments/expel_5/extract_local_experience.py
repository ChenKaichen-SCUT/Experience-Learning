"""The one new policy: ask once for a span; inject only verbatim source records."""
import math
import re
import time
from common5 import *

BEFORE="[Earlier historical steps omitted.]"
AFTER="[Later historical steps omitted.]"
KEYS={"decision_problem","evidence_status","start_step","end_step","selection_reason"}
def parse(text,n):
    s=text.strip()
    m=re.fullmatch(r"```(?:json)?\s*\n([\s\S]*?)\n?```",s,re.IGNORECASE)
    if m:s=m[1].strip()
    def clean(items):
        d=dict(items)
        if len(d)!=len(items):raise ValueError("duplicate_key")
        return d
    try:v=json.loads(s,object_pairs_hook=clean)
    except (ValueError,TypeError):return None,"invalid_json"
    if not isinstance(v,dict) or set(v)!=KEYS or any(not isinstance(v[k],str) or not v[k].strip() for k in ("decision_problem","selection_reason")):return None,"invalid_schema"
    a,b=v["start_step"],v["end_step"]
    if v["evidence_status"]=="uncertain" and a is None and b is None:return v,"uncertain"
    if v["evidence_status"]!="matched" or type(a) is not int or type(b) is not int:return v,"invalid_schema"
    if not 1<=a<=b<=n:return v,"invalid_range"
    return v,"whole" if (a,b)==(1,n) else "partial"

def make_local(q,response_text,fault=None):
    hist=src(q["source"]);ss=hist["steps"];n=len(ss)
    v,reason=(None,fault) if fault else parse(response_text,n)
    a,b=(v["start_step"],v["end_step"]) if reason in ("whole","partial") else (None,None)
    if reason=="partial":
        pieces=[hist["opening"]]+([BEFORE] if a>1 else [])+[s["original_text"] for s in ss[a-1:b]]+([AFTER] if b<n else [])
        body="\n".join(pieces)
    else:body=hist["body"]
    same=body==hist["body"]
    return dict(t=q["t"],source=q["source"],source_sha256=hist["body_sha256"],source_trajectory_sha256=hist["source_sha256"],status=reason,
        start_step=a,end_step=b,original_steps=n,delivered_steps=(b-a+1 if a else n),original_chars=len(hist["body"]),delivered_chars=len(body),
        selected_content=body,selected_content_sha256=texthash(body),byte_identical_to_full=same,analysis_only=v,
        source_event_sha256=[s["event_sha256"] for s in (ss[a-1:b] if a else ss)],opening_sha256=texthash(hist["opening"]))
def test_parser():
    base={"decision_problem":"decision","evidence_status":"matched","start_step":1,"end_step":2,"selection_reason":"evidence"}
    assert parse(json.dumps(base),2)[1]=="whole" and parse(json.dumps(base),3)[1]=="partial"
    assert parse("```json\n"+json.dumps(base)+"\n```",2)[1]=="whole"
    for a,b in ((0,2),(2,1),(1,4),(True,2)):
        assert parse(json.dumps(dict(base,start_step=a,end_step=b)),3)[1] in ("invalid_schema","invalid_range")
    assert parse("cannot tell",3)[1]=="invalid_json" and parse(json.dumps(dict(base,evidence_status="uncertain",start_step=None,end_step=None)),3)[1]=="uncertain"
def durable_call(model,q,batch):
    from capacity import confirmed_boundary
    folder=WORK/"extractions"/batch/q["t"]; dest=folder/"response.json";req=folder/"request.json";prior=sorted(folder.glob("error-*.json"))
    if req.exists():assert get(req)==q["request"]
    if not req.exists() and not dest.exists() and not prior:
        try:model.generate(folder,q["request"]["messages"],actor=False,cold=True)
        except Exception:
            prior=sorted(folder.glob("error-*.json"))
            if not prior:raise
    assert get(req)==q["request"] and tag(get(req))==q["request_sha256"]
    if dest.exists():
        e=get(dest);assert e["request_sha256"]==q["request_sha256"]
        return e,None
    if prior:
        assert len(prior)==1
        e=get(prior[0]);assert e["request_sha256"]==q["request_sha256"]
        return e,"native_context_exhausted" if confirmed_boundary(e) else "transport_error"
    return dict(request_sha256=q["request_sha256"],response=None,seconds=None),"interrupted_unreceipted"
def extract(batch):
    test_parser();out=batch_dir(batch);qs=jl(out/"extraction_requests.jsonl")
    model=runtime();res=[];ls=[];tokenfile=WORK/"token_lengths.json";lengths=get(tokenfile) if tokenfile.exists() else {}
    def tokens(s):
        k=texthash(s)
        if k not in lengths:lengths[k]=model.tokens(s);put(tokenfile,lengths)
        return lengths[k]
    with model.serving():
        assert get(OUT/"model_runtime.json")==get(E4/"model_runtime.json")
        for q in qs:
            c,fault=durable_call(model,q,batch);body=c.get("response")
            txt=body["choices"][0]["message"]["content"] if body else None
            local=make_local(q,txt,fault)
            local.update(original_tokens=tokens(src(q["source"])["body"]),delivered_tokens=tokens(local["selected_content"]))
            res.append(dict(t=q["t"],request_sha256=q["request_sha256"],receipt=c,model_output=txt,fault=fault,parsed=local["analysis_only"],status=local["status"]))
            ls.append(local)
            print("extraction",batch,len(ls),"/",len(qs),q["t"],local["status"],flush=True)
    locked_lines(out/"extraction_results.jsonl",res);locked_lines(out/"local_experiences.jsonl",ls)
    lock(out/"extraction_freeze.json",dict(requests=fh(out/"extraction_requests.jsonl"),results=fh(out/"extraction_results.jsonl"),local=fh(out/"local_experiences.jsonl"),
        runtime=fh(OUT/"model_runtime.json"),design=fh(HERE/"design.json"),prompt=fh(HERE/"extractor_prompt.txt"),algorithm=fh(HERE/"extract_local_experience.py")))
if __name__=="__main__":extract(sys.argv[1] if len(sys.argv)>1 else "pilot")
