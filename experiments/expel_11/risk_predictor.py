"""Read-only frozen M2. Live misses use original CPU MPNet, with complete token windows."""
import numpy as np
from common11 import *
from state_action_encoder import vectors_from,spec
from effect_predictor import features,mapping
from engineering.temporal import input_only
from functools import lru_cache

class Risk:
    def __init__(self,phase="regression",replay=False):
        self.phase=phase;self.replay=replay;self.encoder=None
        assert fh(MP)==RISK_SHA
        with np.load(MP,allow_pickle=False) as f:
            self.m={k:f[k] for k in ("scale_mean","scale_std","centers","normalization","gamma","logit","logit_bias")}
        self.bank=vectors_from("inputs")
        self.version=tag([RISK_SHA,fh(E[7]/"feature_config.json"),fh(E[7].parent/"state_action_encoder.py"),fh(E[7].parent/"effect_predictor.py")])
        if replay:
            for r in stream(OUT/"online_embeddings.jsonl.gz"):
                import base64
                b=base64.b64decode(r["f32"]);assert th(r["text"])==r["key"] and sha(b)==r["vector_sha256"] and len(b)==768*4
                assert r["key"] not in self.bank;self.bank[r["key"]]=np.frombuffer(b,dtype="<f4")
    def ensure(self,fields):
        miss={th(v):v for v in fields.values() if v is not None and th(v) not in self.bank}
        if miss and self.replay:raise AssertionError("Missing released online input vector")
        fresh={};dir=WORK/"vectors"
        for k,v in miss.items():
            meta=dir/(k+".json")
            if meta.exists():
                r=get(meta);b=(dir/(k+".f32")).read_bytes();assert r["text"]==v and sha(b)==r["vector_sha256"]
                self.bank[k]=np.frombuffer(b,dtype="<f4")
            else:fresh[k]=v
        if fresh:
            tic=time.perf_counter();sys.path.extend(envpaths())
            from state_context_encoder import backend,vectors
            if self.encoder is None:self.encoder=backend()
            vs,meta=vectors(self.encoder,fresh)
            for k,v in vs.items():
                b=v.astype("<f4").tobytes();raw(dir/(k+".f32"),b)
                put(dir/(k+".json"),dict(key=k,text=fresh[k],vector_sha256=sha(b),metadata=meta[k],first_phase=self.phase))
                self.bank[k]=v
            append(WORK/"encoding_events.jsonl",dict(phase=self.phase,keys=sorted(fresh),seconds=time.perf_counter()-tic))
    def ref(self,b,a):
        if not isinstance(a,str) or not a.strip():raise ValueError("empty dispatched command")
        arg={"dispatched_command":a};input_only(b,arg)
        hist=b["executed_history"];assert b["latest_observation"]==(hist[-1]["visible_observation"] if hist else b["initial_observation"])
        parts,nums=spec(b,arg);self.ensure(parts)
        return dict(text={k:th(s) if s is not None else None for k,s in parts.items()},numeric=nums)
    def batch(self,refs):
        m=self.m;x=features(refs,"M2",self.bank,(m["scale_mean"],m["scale_std"]))[0]
        z=mapping(x,m["centers"],m["normalization"],float(m["gamma"]))
        return (1/(1+np.exp(-(z@m["logit"]+m["logit_bias"][0])))).astype("<f4")
    def predict(self,b,a):
        return float(self.batch([self.ref(b,a)])[0])
@lru_cache(maxsize=1)
def default():return Risk("live")
def predict_risk(visible_state,candidate_action):return default().predict(visible_state,candidate_action)
def freeze_vectors():
    import base64
    rs=[]
    for p in sorted((WORK/"vectors").glob("*.json")):
        r=get(p);b=p.with_suffix(".f32").read_bytes();assert r["vector_sha256"]==sha(b)
        rs.append(dict(**r,f32=base64.b64encode(b).decode()))
    gzrows(OUT/"online_embeddings.jsonl.gz",rs);events=lines(WORK/"encoding_events.jsonl") if (WORK/"encoding_events.jsonl").exists() else []
    jl(OUT/"encoding_events.jsonl",events);return len(rs)
