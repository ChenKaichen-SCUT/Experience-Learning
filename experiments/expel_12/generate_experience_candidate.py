"""One cold greedy transport per arm. All current input comes from the visible-only packet."""
from common12 import *
from retrieve_action_evidence import Retriever,field_texts
from risk12 import Diagnostic,seal_vectors
PROMPT=("Given the current task goal, actual observations, and the original proposed action, propose one genuinely different next action worth considering. "
"If historical decision evidence is provided, use it only as a source of possible action strategies. It is not evidence about the current environment. "
"Observed continuation outcomes describe recorded paths, not necessary consequences of an action. Ground the proposed action in the current visible information. "
"Do not merely repeat or rephrase the original action. Output exactly one candidate action in the native action format.")
def messages(packet,evidence):
    assert set(packet)=={"static","state","original_proposal","current_reasoning"}
    data={k:v for k,v in packet.items() if k!="static"}
    data["historical_decision_evidence"]=evidence
    return [dict(role="user",content=packet["static"]),dict(role="user",content=PROMPT+"\n"+json.dumps(data,ensure_ascii=False,sort_keys=True))]
def parsed(receipt,original,n,parse,canon):
    a=d=None;why="candidate_technical_error"
    if "error" not in receipt:
        body=receipt["response"]["choices"][0]["message"]["content"]
        _,kind,more=parse(body.strip().replace("\n",""),n,False) if isinstance(body,str) and body.strip() else (None,None,{})
        why="candidate_parse_failure"
        if kind=="action" and more.get("action","").strip():
            a=more["action"];d=canon(a)[1];why="same_dispatched_command" if d==canon(original)[1] else "valid_distinct"
    return dict(parsed=a,candidate_dispatch=d,parse_status=why,valid_distinct=why=="valid_distinct",final_dispatch=d if why=="valid_distinct" else canon(original)[1],final_proposal=a if why=="valid_distinct" else original)
def attempt(model,folder,msg):
    q=folder/"request.json";r=folder/"response.json"
    if not q.exists():
        try:model.generate(folder,msg,actor=True,cold=True)
        except (OSError,RuntimeError,ValueError):
            if not q.exists():raise
    assert q.exists();req=get(q);assert req["messages"]==msg and req["max_tokens"]==-1 and req["cache_prompt"] is False
    errs=sorted(folder.glob("error-*.json"))
    receipt=get(r) if r.exists() else get(errs[0]) if errs else dict(error="interrupted attempted request without response",request_sha256=tag(req),response=None)
    assert receipt["request_sha256"]==tag(req)
    return req,receipt
def main():
    from threadpoolctl import threadpool_limits
    fixed=get(OUT/"algorithm_freeze.json");verify_files(fixed["files"])
    packets=lines(OUT/"generation_inputs.jsonl.gz");parse,canon=commands();model=runtime();risk=Diagnostic(live=True);retr=Retriever(risk.bank);results=[];recalls=[];preds=[];start=time.perf_counter()
    with threadpool_limits(4),model.serving():
        assert get(OUT/"model_runtime.json")==get(E[11]/"model_runtime.json")
        for row in packets:
            t=row["t"];packet=row["packet"];b=packet["state"];n=len(b["executed_history"])+1;orig=packet["original_proposal"]
            ods=canon(orig)[1];scores={};arms={}
            for arm in ARMS:
                ctx=[]
                if arm=="G1":
                    risk.ensure(field_texts(b));sources=retr.recall(b);recalls.append(dict(t=t,query_sha256=tag(b),sources=sources));ctx=[s["evidence"] for s in sources]
                req,rec=attempt(model,WORK/"candidates"/t/arm,messages(packet,ctx))
                arms[arm]=dict(**parsed(rec,orig,n,parse,canon),request=req,receipt=rec,request_sha256=tag(req))
            for key,act in [("O",ods)]+[(a,arms[a]["final_dispatch"]) for a in ARMS]:
                ref=risk.ref(b,act);p=float(risk.batch([ref])[0]);scores[key]=dict(dispatch=act,risk=p,input_sha256=tag([b,act]),features=ref)
            results.append(dict(t=t,packet_sha256=tag(packet),original_proposal=orig,original_dispatch=ods,arms=arms))
            preds.append(dict(t=t,visible_sha256=tag(b),model_sha256=PARAM_SHA,feature_version=risk.version,scores=scores))
            print("Sealed candidate pair",t,flush=True)
    gzrows(OUT/"candidate_generation_results.jsonl.gz",results);gzrows(OUT/"retrieved_evidence.jsonl.gz",recalls);jl(OUT/"candidate_risk_predictions.jsonl",preds);seal_vectors()
    locked(OUT/"generation_time.json",dict(seconds=time.perf_counter()-start)) if not (OUT/"generation_time.json").exists() else None
    names=("candidate_generation_results.jsonl.gz","retrieved_evidence.jsonl.gz","candidate_risk_predictions.jsonl","additional_embeddings.jsonl.gz","encoding_events.jsonl","model_runtime.json","generation_time.json")
    locked(OUT/"candidate_freeze.json",dict(algorithm=fh(OUT/"algorithm_freeze.json"),files=files(OUT/k for k in names),pairs=len(results),qwen_attempts=len(results)*2))
if __name__=="__main__":main()
