"""A state-only index. No action, terminal outcome or risk participates in ranking."""
from collections import defaultdict
import numpy as np
from common12 import *
FIELDS=("task","opening","latest","history")
def field_texts(b):
    hist="\n".join(f"Step {q['step']}\nAction: {q['dispatched_command']}\nObservation: {q['visible_observation']}" for q in b["executed_history"])
    return dict(task=b["task"],opening=b["initial_observation"],latest=b["latest_observation"],history=hist or None)
def source_state(x):return dict(task=x["task_goal"],initial_observation=x["initial_observation"],latest_observation=x["latest_observation"],executed_history=x["executed_history"])
def keys(b):return {k:th(v) if v is not None else None for k,v in field_texts(b).items()}
def index_rows():
    groups=defaultdict(list)
    for x in stream(OUT/"action_experience_bank.jsonl.gz"):groups[x["decision_state_id"]].append(x)
    refs={r["input_id"]:r["text"] for c in "UV" for r in stream(E[7]/"features"/(c+".jsonl.gz"))}
    rows=[]
    for sid,xs in sorted(groups.items()):
        if len(xs)<2:continue
        x=xs[0];b=source_state(x);ks=keys(b)
        for y in xs:
            assert source_state(y)==b and (x["source_game_id"],x["reset_sha256"],x["verified_prefix_hash"])==(y["source_game_id"],y["reset_sha256"],y["verified_prefix_hash"])
            assert ks=={k:refs[y["source_receipt_refs"]["input_id"]][k] for k in FIELDS}
        rows.append(dict(state_id=sid,source_game_id=x["source_game_id"],field_keys=ks,experience_ids=[y["experience_id"] for y in xs]))
    return rows
class Retriever:
    def __init__(self,bank):
        self.bank=bank;self.rows=lines(OUT/"retrieval_index.jsonl.gz")
        self.exp={x["experience_id"]:x for x in stream(OUT/"action_experience_bank.jsonl.gz")}
        self.mat={k:np.stack([self.unit(r["field_keys"][k]) for r in self.rows]) for k in FIELDS}
    def unit(self,k):
        if k is None:return np.zeros(768,dtype=np.float64)
        v=np.asarray(self.bank[k],dtype=np.float64);return v/np.linalg.norm(v)
    def recall(self,b):
        ks=keys(b);sim=np.stack([np.einsum("ij,j->i",self.mat[k],self.unit(ks[k]),optimize=False) for k in FIELDS])
        mean=sim.mean(axis=0);chosen=[];used=set()
        for i in sorted(range(len(mean)),key=lambda i:(-mean[i],self.rows[i]["state_id"])):
            r=self.rows[i];g=r["source_game_id"]
            if g in used:continue
            used.add(g);xs=[self.exp[h] for h in r["experience_ids"]];x=xs[0]
            content=dict(source_state=source_state(x),observed_choices=[dict(actual_action=y["actual_action"],actual_feedback=y["actual_feedback"],visible_feedback=y["visible_feedback"],explicit_no_effect=y["explicit_no_effect"],observed_continuation_outcomes=y["observed_terminal_outcomes"]) for y in xs])
            chosen.append(dict(**r,verified_prefix_hash=x["verified_prefix_hash"],field_cosines={k:float(sim[j,i]) for j,k in enumerate(FIELDS)},similarity=float(mean[i]),cosine_distance=float(1-mean[i]),evidence=content))
            if len(chosen)==3:break
        return chosen
def main():
    rs=index_rows();gzrows(OUT/"retrieval_index.jsonl.gz",rs)
    locked(OUT/"retrieval_index_manifest.json",dict(states=len(rs),games=len({r["source_game_id"] for r in rs}),fields=list(FIELDS),design=get(HERE/"design.json")["retrieval"],index_sha256=fh(OUT/"retrieval_index.jsonl.gz"),memory_sha256=fh(OUT/"action_experience_bank.jsonl.gz"),mpnet=fh(E[7]/"embeddings/inputs/manifest.json")))
if __name__=="__main__":main()
