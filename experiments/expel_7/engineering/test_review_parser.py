from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common7 import *
from engineering.review_action_v2 import decide
def run():
    sys.path.insert(0,str(E[6].parent))
    from native_adapter import portable_parser,canon_function
    w=get(E[6]/"native_adapter_witness.json");parser=portable_parser(w);canon=canon_function(w);rows=[]
    from review_action import decide as original
    for arm in "BC":
        for p in sorted((E[6]/"episodes"/arm).glob("*.json.gz")):
            z=objgz(p)
            for r in z["reviews"]:
                old=r["decision"];c=r["call"];args=(r["state"]["proposed_action"],r["retrieved_ids"],parser,r["step"])
                assert old==original(c,*args)
                new=decide(c["model_output"],*args,c["fault"]);a=new["action_decision"];audit=new["citation_audit"]
                assert not a["valid"] or a["code"] in ("keep","replace","same_command")
                if old["reason_code"]!="unprovided_reference":assert a["final_action"]==old["final_action"]
                else:assert audit["unprovided_or_malformed_ids"]
                rows.append(dict(t=z["t"],arm=arm,step=r["step"],request_sha256=tag(c["request"]),response_sha256=tag(c["receipt"]),old_code=old["reason_code"],new_code=a["code"],previous=r["final_dispatch_spelling"],new=canon(a["final_action"])[1],valid_action=a["valid"],citation_audit=audit))
    prop="previous";tests=[]
    for v,expect in [({},prop),({"decision":"bad","action":"next"},prop),({"decision":"replace","action":"think: waiting"},prop),({"decision":"replace","action":""},prop),({"decision":"replace","action":"x\ny"},prop),({"decision":"replace","action":"next","used_experience_ids":False},"next"),({"decision":"keep","reason":12},prop),({"decision":"replace","action":"next","used_experience_ids":["bad"]},"next")]:
        for eligible in ([],["known"]):
            a=decide(json.dumps(v),prop,eligible,parser,1);assert a["action_decision"]["final_action"]==expect
        tests.append(dict(input=v,expected=expect))
    return dict(total=len(rows),by_arm={a:dict(reviews=sum(r["arm"]==a for r in rows),changed_dispatch=sum(r["arm"]==a and r["previous"]!=r["new"] for r in rows),changed_code=sum(r["arm"]==a and r["old_code"]!=r["new_code"] for r in rows),invalid_references=sum(r["arm"]==a and bool(r["citation_audit"]["unprovided_or_malformed_ids"]) for r in rows)) for a in "BC"},records=rows,synthetic_protocol_checks=tests,environment_calls=0,Qwen_generations=0)
if __name__=="__main__":v=run();locked(OUT/"review_parser_regression.json",v);print(v["by_arm"])
