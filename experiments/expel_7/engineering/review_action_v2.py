"""An action parser and a separate reference audit. Neither depends on an environment vocabulary."""
import json,re
def parse_text(s):
    if not isinstance(s,str):return None
    s=s.strip();m=re.fullmatch(r"```(?:json)?\s*\n([\s\S]*?)\n?```",s,re.I)
    if m:s=m[1]
    def unique(pairs):
        d=dict(pairs)
        if len(d)!=len(pairs):raise ValueError("duplicate JSON key")
        return d
    try:v=json.loads(s,object_pairs_hook=unique)
    except (ValueError,TypeError):return None
    return v if isinstance(v,dict) else None
def action_fields(v,proposal,parser,step,fault=None):
    def hold(code,valid=False):return dict(valid=valid,code=code,final_action=proposal)
    if fault:return hold(fault)
    if v is None:return hold("invalid_json")
    if v.get("decision")=="keep":return hold("keep",True)
    if v.get("decision")!="replace":return hold("invalid_decision")
    s=v.get("action")
    if not isinstance(s,str) or not s.strip() or "\n" in s or "\r" in s:return hold("invalid_replacement")
    s=s.strip();_,kind,other=parser(s if s.startswith(">") else "> "+s,step,False)
    if kind!="action" or not other.get("action","").strip():return hold("invalid_replacement")
    cmd=other["action"];return dict(valid=True,code="replace" if cmd!=proposal else "same_command",final_action=cmd)
def audit(v,eligible):
    v=v or {};ids=v.get("used_experience_ids");good=[];bad=[]
    if isinstance(ids,list):
        for i in ids:
            if isinstance(i,str) and i in eligible:good.append(i)
            else:bad.append(i)
    return dict(reference_list_valid=isinstance(ids,list),provided_ids=good,unprovided_or_malformed_ids=bad,
        reason_valid=isinstance(v.get("reason"),str),reason=v.get("reason") if isinstance(v.get("reason"),str) else None)
def decide(raw,proposal,eligible,parser,step,fault=None):
    v=parse_text(raw);return dict(action_decision=action_fields(v,proposal,parser,step,fault),citation_audit=audit(v,eligible))
