"""Rebuild the registered learning inputs identically from the pinned pre-study files."""
from common6 import *
def register():
    code=("common6.py","design.json","learn_decision_experiences.py","learn_prompt.txt","prepare_decision_contrasts.py","prepare_pilot.py","review_prompt.txt")
    data=("decision_contrast_catalog.jsonl","learning_manifest.json","pilot_manifest.json");runtime=E4/"model_runtime.json"
    locked(OUT/"learning_freeze.json",dict(base=START,baseline_rules=fh(ONE/"final_rules_p1.json"),
        code={n:fh(HERE/n) for n in code},data={n:fh(OUT/n) for n in data},runtime=fh(runtime),runtime_config=get(runtime)))
if __name__=="__main__":register()
