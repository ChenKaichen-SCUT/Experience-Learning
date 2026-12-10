"""Frozen pre-action E/P and independent observed-state D. No future or outcome arguments."""
import numpy as np
from common10 import *
from engineering.temporal import input_only
from state_action_encoder import spec,vectors_from
from effect_predictor import features,mapping,ZERO
from state_texts import texts,FIELDS
from functools import lru_cache

def read_npz(p):
    with np.load(p,allow_pickle=False) as q:return {k:q[k] for k in q.files}

class Online:
    def __init__(self):
        self.hashes=[fh(p) for p in MODELS];seal=get(OUT/"checkpoint_manifest.json")
        assert self.hashes==[seal["sha256"][rel(p)] for p in MODELS]
        self.m,self.p,self.d=map(read_npz,MODELS)
        self.bank=vectors_from("inputs")
        for stem,h in get(E[9]/"embedding/manifest.json")["parts"].items():
            fp=E[9]/"embedding"/(stem+".f32.gz");mp=E[9]/"embedding"/(stem+".json")
            assert fh(fp)==h["vectors"] and fh(mp)==h["metadata"]
            vs=np.frombuffer(gzip.decompress(fp.read_bytes()),dtype="<f4").reshape(-1,768)
            self.bank.update(zip(get(mp)["keys"],vs,strict=True))
        self.encoder=None
    def keys(self,fields):
        missing={th(s):s for s in fields.values() if s is not None and th(s) not in self.bank}
        if missing:
            tic=time.perf_counter();sys.path.extend(envpaths())
            from state_context_encoder import backend,vectors
            if self.encoder is None:self.encoder=backend()
            out,meta=vectors(self.encoder,missing);self.bank.update(out)
            append(WORK/"native_encodings.jsonl",dict(seconds=time.perf_counter()-tic,metadata=meta,vector_sha256={k:__import__("hashlib").sha256(v.tobytes()).hexdigest() for k,v in out.items()}))
        return {k:th(s) if s is not None else None for k,s in fields.items()}
    def action_ref(self,b,a):
        assert isinstance(a,str) and a.strip()
        arg={"dispatched_command":a};input_only(b,arg);texts(b)
        d,n=spec(b,arg);return dict(text=self.keys(d),numeric=n)
    def state_ref(self,b):
        input_only(b,{"dispatched_command":""})
        return dict(text=self.keys(texts(b)),depth=len(b["executed_history"]))
    def score(self,refs):
        m=self.m
        x=features(refs,"M2",self.bank,(m["scale_mean"],m["scale_std"]))[0]
        z=mapping(x,m["centers"],m["normalization"],float(m["gamma"]))
        risk=(1/(1+np.exp(-(z@m["logit"]+m["logit_bias"][0])))).astype("<f4")
        return risk,z@self.p["coef"]
    def distance(self,refs):
        d=self.d;x=np.empty((len(refs),3073),np.float64)
        for i,k in enumerate(FIELDS):
            x[:,768*i:768*(i+1)]=np.stack([self.bank[r["text"][k]] if r["text"][k] else ZERO for r in refs])
        x[:,-1]=(np.array([r["depth"] for r in refs])-float(d["scale_mean"]))/float(d["scale_std"])
        return mapping(x,d["centers"],d["normalization"],float(d["gamma"]))@d["coef"]+float(d["intercept"])
    def candidates(self,b,actions):
        r,p=self.score([self.action_ref(b,a) for a in actions])
        return [dict(dispatched_command=a,p_no_effect=float(y),progress_score=float(s),effect_model_hash=self.hashes[0],progress_model_hash=self.hashes[1]) for a,y,s in zip(actions,r,p,strict=True)]
@lru_cache(maxsize=1)
def engine():return Online()
def predict_candidate(before,candidate_action):return engine().candidates(before,[candidate_action])[0]
def predict_state_distance(visible_state):return float(engine().distance([engine().state_ref(visible_state)])[0])

