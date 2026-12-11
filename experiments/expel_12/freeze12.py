from common12 import *
def main():
    names=["common12.py","checkpoint.py","build_action_memory.py","retrieve_action_evidence.py","select_diagnostic_states.py","generate_experience_candidate.py","risk12.py","controlled_candidate_branch.py","design.json","resolved_config.yaml","PROTOCOL.zh.md","freeze12.py"]
    artifacts=["checkpoint_manifest.json","action_experience_bank.jsonl.gz","source_receipt_locators.jsonl.gz","action_memory_manifest.json","retrieval_index.jsonl.gz","retrieval_index_manifest.json","diagnostic_state_manifest.json","generation_inputs.jsonl.gz","original_replay_proofs.jsonl"]
    ps=[HERE/n for n in names]+[OUT/n for n in artifacts]
    assert len(states())==15 and len(lines(OUT/"original_replay_proofs.jsonl"))==15
    locked(OUT/"algorithm_freeze.json",dict(files=files(ps),historical_base=BASE,bank_checkpoint=git("log","-1","--format=%H","--",rel(OUT/"action_memory_manifest.json")),gate=get(HERE/"design.json")["gate"],candidate_budget=30,branch_budget=30))
if __name__=="__main__":main()
