"""Portable data utilities; no previous study is ever used as a writable run directory."""
import json
import os
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
E4=HERE.parent/"expel_4"/"outputs";E5=HERE.parent/"expel_5"/"outputs"
sys.path.insert(0,str(E4.parent))
from shared4 import ZERO,ONE,TWO,THREE,pack,tag,sha,fh,csvout,csvrows,get,put,raw,gz,ungz,jl,dumpjl,costs,raw_ref
START="ab31057bdf3ebbd4778e9555a2b371200d16601c"
OUT=Path(os.environ.get("EXPEL6_OUT",HERE/"outputs")).resolve();WORK=Path(os.environ.get("EXPEL6_WORK",ROOT/".local/expel6")).resolve()
OUT.mkdir(parents=True,exist_ok=True)
def locked(p,x):
    if p.exists():assert get(p)==x,p
    else:put(p,x)
def locked_lines(p,xs):
    b=b"".join(pack(x)+b"\n" for x in xs)
    if p.exists():assert p.read_bytes()==b,p
    else:raw(p,b)
def prompt(name):return (HERE/name).read_text(encoding="utf8").strip()
def req(messages):
    return dict(model="qwen3-8b-local",messages=messages,stream=False,temperature=0,top_k=1,top_p=1,min_p=0,repeat_penalty=1,seed=42,
        cache_prompt=False,max_tokens=-1,chat_template_kwargs={"enable_thinking":False})
def json_obj(text):
    import re
    s=text.strip();m=re.fullmatch(r"```(?:json)?\s*\n([\s\S]*?)\n?```",s,re.I)
    if m:s=m[1].strip()
    def unique(items):
        d=dict(items)
        if len(d)!=len(items):raise ValueError("duplicate key")
        return d
    try:v=json.loads(s,object_pairs_hook=unique)
    except (TypeError,ValueError):return None
    return v if isinstance(v,dict) else None
def structured_call(model,folder,request):
    from capacity import confirmed_boundary
    p=folder/"request.json";out=folder/"response.json";errors=sorted(folder.glob("error-*.json"))
    if p.exists():assert get(p)==request
    if not p.exists() and not out.exists() and not errors:
        try:model.generate(folder,request["messages"],actor=False,cold=True)
        except Exception:
            errors=sorted(folder.glob("error-*.json"))
            if not errors:raise
    assert get(p)==request
    if out.exists():receipt=get(out);fault=None
    elif errors:
        assert len(errors)==1;receipt=get(errors[0]);fault="native_context_exhausted" if confirmed_boundary(receipt) else "transport_error"
    else:receipt=dict(request_sha256=tag(request),response=None,seconds=None);fault="interrupted_unreceipted"
    assert receipt["request_sha256"]==tag(request)
    text=receipt["response"]["choices"][0]["message"]["content"] if receipt.get("response") else None
    return dict(request=request,receipt=receipt,model_output=text,fault=fault)
def runtime():
    import shared4
    shared4.OUT=OUT;shared4.WORK=WORK;WORK.mkdir(exist_ok=True,parents=True)
    return shared4.configure()
def total(rows):
    rr=list(rows);return {k:sum(x[k] for x in rr) for k in costs([])}
def usage(call):
    e=call["receipt"];body=e.get("response");v=costs([])
    if body:
        u=body["usage"];v.update(requests=1,responses=1,input_tokens=u["prompt_tokens"],output_tokens=u["completion_tokens"])
    elif call["fault"]!="interrupted_unreceipted":v.update(requests=1,refused_input_tokens=e.get("input_tokens",0))
    return v
