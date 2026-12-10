"""Read-only public predictor for a supplied visible prefix and candidate. Never dispatches an action."""
import numpy as np
from common7 import *
from engineering.temporal import input_only
from state_action_encoder import spec,BLOCKS,MODES
from effect_predictor import features,outputs
class ActionEffectPredictor:
    def __init__(self,split="UV_N",mode="M2",native_new_text=False):
        if mode not in MODES:raise ValueError("unknown mode")
        self.mode=mode;self.use_native=native_new_text;self.encoder=None;self.cache={}
        from state_action_encoder import vectors_from
        self.cache.update(vectors_from("inputs"))
        p=OUT/"models"/split/mode/"parameters.npz";seal=get(OUT/"trained_predictor_manifest.json")["models"][split][mode]
        assert fh(p)==seal["parameters"];self.version=seal["parameters"];self.training=seal["train_packet"]
        with np.load(p,allow_pickle=False) as z:self.params={k:z[k] for k in z.files}
    def predict(self,before,candidate_action):
        a=dict(dispatched_command=candidate_action) if isinstance(candidate_action,str) else candidate_action
        record=input_only(before,a);d,num=spec(record["before"],record["action"]);keys={k:(th(s) if s is not None else None) for k,s in d.items()}
        todo={keys[k]:d[k] for k in BLOCKS[self.mode] if keys[k] is not None and keys[k] not in self.cache}
        if todo:
            if not self.use_native:raise ValueError("Unseen text requires the pinned native MPNet. Set native_new_text=True.")
            sys.path.extend(envpaths());from state_context_encoder import backend,vectors
            if self.encoder is None:self.encoder=backend()
            self.cache.update(vectors(self.encoder,todo)[0])
        x,_,_=features([dict(text=keys,numeric=num)],self.mode,self.cache,(self.params["scale_mean"],self.params["scale_std"]))
        p,v=outputs(x,self.params);return dict(p_no_effect=float(p[0]),predicted_observation_vector=v[0],model_sha256=self.version,training_packet_sha256=self.training)
