"""Learned condition retrieval, full native-window MPNet encoding, and portable distance evidence."""
import base64
import math
import struct
import time
from common6 import *
def document(e):
    a=e["inference"];f=e["observed_facts"]
    return json.dumps(dict(decision_problem=a["decision_problem"] if a else f["task"],
        observable_conditions=a["observable_conditions"] if a else [f["latest_shared_observation"]],
        historical_decision_alternatives=sorted(s["first_different_action"] for s in f["alternatives"])),ensure_ascii=False,separators=(",",":"))
def question(ctx):
    return json.dumps(dict(current_task=ctx["current_task"],latest_visible_observation=ctx["current_visible_state"],current_reasoning=ctx["current_reasoning"],proposed_action=ctx["proposed_action"]),ensure_ascii=False,separators=(",",":"))
def key(t):return sha(t.encode())
def unpack(s):return struct.unpack("<768f",base64.b64decode(s,validate=True))
def rank(vec,lookup):
    scored=[(math.fsum((a-b)**2 for a,b in zip(vec,w,strict=True)),i) for i,w in lookup.items()]
    return [dict(experience_id=i,squared_l2=d) for d,i in sorted(scored)[:3]]
def encode(m,texts):
    from state_context_encoder import vectors
    vs,meta=vectors(m,texts)
    return {k:dict(tokens=meta[k],vector_base64=base64.b64encode(vs[k].tobytes()).decode("ascii")) for k in vs}
def build():
    from state_context_encoder import backend
    tic=time.perf_counter();bank=jl(OUT/"decision_experience_bank.jsonl")
    assert fh(OUT/"decision_experience_bank.jsonl")==get(OUT/"bank_freeze.json")["bank"]
    docs={e["experience_id"]:document(e) for e in bank};assert len(docs)==len(bank)>=3
    m=backend();vs=encode(m,{key(t):t for t in docs.values()})
    index=dict(bank_sha256=fh(OUT/"decision_experience_bank.jsonl"),revision=get(ZERO/"environment_info.json")["embedding"]["revision"],capacity=m.max_seq_length,
        special=m.tokenizer.num_special_tokens_to_add(pair=False),documents=docs,vectors=vs,seconds=time.perf_counter()-tic)
    gz(OUT/"decision_index.json.gz",index);print("Index",len(docs),"experiences",flush=True)
class Memory:
    def __init__(self):
        from state_context_encoder import backend
        self.bank={v["experience_id"]:v for v in jl(OUT/"decision_experience_bank.jsonl")};idx=ungz(OUT/"decision_index.json.gz")
        assert idx["bank_sha256"]==fh(OUT/"decision_experience_bank.jsonl") and idx["documents"]=={i:document(z) for i,z in self.bank.items()}
        self.lookup={i:unpack(idx["vectors"][key(t)]["vector_base64"]) for i,t in idx["documents"].items()};self.model=backend()
    def retrieve(self,ctx):
        t=question(ctx);k=key(t);path=WORK/"query_vectors"/(k+".json");start=time.perf_counter()
        if path.exists():
            x=get(path);cached=True
        else:
            v=encode(self.model,{k:t})[k];x=dict(text_sha256=k,**v,initial_encoding_seconds=time.perf_counter()-start);put(path,x);cached=False
        rt=time.perf_counter();hits=rank(unpack(x["vector_base64"]),self.lookup)
        return [self.bank[r["experience_id"]] for r in hits],dict(query=t,hits=hits,vector=x,encoding_cache_hit=cached,ranking_seconds=time.perf_counter()-rt,total_seconds=time.perf_counter()-start)
if __name__=="__main__":build()
