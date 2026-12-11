"""Run the frozen decision rule. Every inference argument is visible before dispatch."""
import base64
import numpy as np
from common13 import *
import risk_predictor
from risk12 import Diagnostic
from risk_intervention import choose
from retrieve_action_evidence import Retriever, field_texts
from generate_experience_candidate import messages, parsed, attempt

class Risk13(Diagnostic):
    def __init__(self, phase, offline=False):
        super().__init__(live=True)
        risk_predictor.WORK = WORK
        self.phase = phase
        self.replay = offline
        if offline:
            for row in stream(OUT / "online_embeddings.jsonl.gz"):
                data = base64.b64decode(row["f32"])
                assert len(data)==3072 and sha(data)==row["vector_sha256"] and th(row["text"])==row["key"]
                assert row["key"] not in self.bank
                self.bank[row["key"]] = np.frombuffer(data, dtype="<f4")

def save_vectors():
    rows=[]
    for p in sorted((WORK/"vectors").glob("*.json")):
        record=get(p)
        data=p.with_suffix(".f32").read_bytes()
        assert sha(data)==record["vector_sha256"]
        rows.append(dict(**record,f32=base64.b64encode(data).decode()))
    gzrows(OUT/"online_embeddings.jsonl.gz",rows)
    events=WORK/"encoding_events.jsonl"
    jl(OUT/"encoding_events.jsonl",lines(events) if events.exists() else [])

def alternative(arm, model, folder, packet, risk, retriever, parser, canon):
    sources=[]
    recall_seconds=0.
    if arm=="C":
        start=time.perf_counter()
        try:
            risk.ensure(field_texts(packet["state"]))
            sources=retriever.recall(packet["state"])
        except (ValueError, RuntimeError, ArithmeticError, OSError, KeyError) as exc:
            return dict(usable=False,reason="retrieval_technical_error",error=repr(exc),dispatch=None,
                        sources=[],retrieval_seconds=time.perf_counter()-start)
        recall_seconds=time.perf_counter()-start
    request,receipt=attempt(model,folder,messages(packet,[r["evidence"] for r in sources]))
    proposal=packet["original_proposal"]
    step=len(packet["state"]["executed_history"])+1
    result=parsed(receipt,proposal,step,parser,canon)
    return dict(usable=result["valid_distinct"],reason=result["parse_status"],parsed=result["parsed"],
                dispatch=result["candidate_dispatch"],request=request,receipt=receipt,request_sha256=tag(request),
                response_sha256=tag(receipt.get("response")),sources=sources,retrieval_seconds=recall_seconds)

def decide(arm, model, folder, static, state, proposal, thoughts, risk, retriever, parser, canon):
    assert arm in ("B","C")
    packet=dict(static=static,state=state,original_proposal=proposal,current_reasoning=thoughts)
    return choose(state,canon(proposal)[1],risk.predict,
                  lambda:alternative(arm,model,folder,packet,risk,retriever,parser,canon))
