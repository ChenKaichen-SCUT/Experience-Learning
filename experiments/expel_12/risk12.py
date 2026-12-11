"""Only the diagnostic E7 head. Prior text caches are content addressed, never outcome sources."""
import base64
import numpy as np
from common12 import *
import risk_predictor as old
class Diagnostic(old.Risk):
    def __init__(self,live=False):
        old.OUT=E[11]
        super().__init__(replay=True)
        old.WORK=WORK;self.phase="diagnostic";self.replay=not live
        if not live:
            for r in stream(OUT/"additional_embeddings.jsonl.gz"):
                b=base64.b64decode(r["f32"]);assert sha(b)==r["vector_sha256"] and th(r["text"])==r["key"] and r["key"] not in self.bank
                self.bank[r["key"]]=np.frombuffer(b,dtype="<f4")
def seal_vectors():
    rs=[]
    for p in sorted((WORK/"vectors").glob("*.json")):
        r=get(p);b=p.with_suffix(".f32").read_bytes();assert r["vector_sha256"]==sha(b)
        rs.append(dict(**r,f32=base64.b64encode(b).decode()))
    gzrows(OUT/"additional_embeddings.jsonl.gz",rs)
    jl(OUT/"encoding_events.jsonl",lines(WORK/"encoding_events.jsonl") if (WORK/"encoding_events.jsonl").exists() else [])
