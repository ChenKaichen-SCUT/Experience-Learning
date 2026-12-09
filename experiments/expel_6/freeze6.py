"""Seal all inference code and the memory before B or C is allowed to access a new game."""
from common6 import *
FILES=["common6.py","design.json","learn_prompt.txt","review_prompt.txt","prepare_decision_contrasts.py","learn_decision_experiences.py","decision_memory.py","native_adapter.py","access6.py","review_action.py","evaluate_decisions.py","prepare_pilot.py","resolved_config.yaml","freeze6.py","sequence6.py"]
def freeze():
    locked(OUT/"formal_freeze.json",dict(code={f:fh(HERE/f) for f in FILES},base=START,bank=fh(OUT/"decision_experience_bank.jsonl"),bank_freeze=fh(OUT/"bank_freeze.json"),
        index=fh(OUT/"decision_index.json.gz"),test=fh(OUT/"pilot_manifest.json"),witness=fh(OUT/"native_adapter_witness.json"),
        rules=fh(ONE/"final_rules_p1.json"),runtime_config=get(OUT/"model_runtime.json"),protocol=fh(HERE/"PROTOCOL.zh.md")))
if __name__=="__main__":freeze()
