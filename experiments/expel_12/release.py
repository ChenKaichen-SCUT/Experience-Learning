from common12 import *
def main():
    groups=[("experience bank",["action_memory_manifest.json","action_experience_bank.jsonl.gz","checkpoint_manifest.json"]),
            ("diagnostic cohort and algorithm",["algorithm_freeze.json","diagnostic_state_manifest.json","original_replay_proofs.jsonl","retrieval_index_manifest.json"]),
            ("all candidates before execution",["candidate_freeze.json","candidate_generation_results.jsonl.gz","candidate_risk_predictions.jsonl","retrieved_evidence.jsonl.gz"]),
            ("real paths before analysis",["outcome_freeze.json","controlled_execution_episodes.jsonl","prefix_verification.jsonl"])]
    stages=[]
    for milestone,ns in groups:
        ps=[rel(OUT/n) for n in ns];r=git("log","--diff-filter=A","-1","--format=%H","--",ps[0]);assert len(r)==40
        assert all(git("rev-parse",r+":"+k)==git("hash-object",str(ROOT/k)) for k in ps)
        stages.append(dict(milestone=milestone,commit=r,files=ps))
    path=OUT/"release_manifest.json"
    put(path,dict(engineering_base=BASE,milestones=MILE,stages=stages,files=files(p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=path)))
if __name__=="__main__":main()
