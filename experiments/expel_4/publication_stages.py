"""Record prior freeze commits from Git; verify ancestry and identical file or directory trees."""
import subprocess
from shared4 import HERE,OUT,ROOT,START,put

def render():
    def git(*args):return subprocess.check_output(["git",*args],cwd=ROOT).decode().strip()
    base=HERE.relative_to(ROOT).as_posix()+"/"
    stages=[
        ("design_and_new_games","design.json",["PROTOCOL.zh.md","design.json","dynamic_selector.py","collect_state_feedback.py","branch4.py","world4.py",
            "outputs/decision_state_manifest.json","outputs/learning_prefixes","outputs/independent_test_manifest.json","outputs/independent_resets.json",
            "outputs/local_prediction_freeze.json","outputs/local_predictions"]),
        ("formal_algorithms_before_test_inference","outputs/formal_freeze.json",["outputs/formal_freeze.json","outputs/state_feedback.jsonl",
            "outputs/state_episodes","outputs/prefix_verification.jsonl","outputs/state_feedback_collection_cost.json",
            "outputs/state_diagnostics.json","outputs/state_diagnostic_freeze.json","outputs/learning_encoding.json","outputs/test_visible_catalog.json",
            "outputs/collection_freeze.json","resolved_config.yaml","evaluate_dynamic.py","state_context_encoder.py","diagnose_states.py"]),
        ("actions_before_formal_suffixes","outputs/formal_execution_plan.json",["outputs/formal_execution_plan.json","outputs/test_prefixes",
            "outputs/matched_random_mask.json","outputs/dynamic_selection_predictions.jsonl","outputs/formal_selector_bundle.json.gz",
            "outputs/test_encoding.json","outputs/test_decision_states.json"])]
    records=[];previous=START
    for stage,anchor,files in stages:
        commits=git("log","--diff-filter=A","--format=%H","--",base+anchor).splitlines();assert len(commits)==1
        rev=commits[0]
        git("merge-base","--is-ancestor",previous,rev);git("merge-base","--is-ancestor",rev,"HEAD");assert previous!=rev
        files=[base+f for f in files]
        for f in files:
            assert git("rev-parse","--verify",rev+":"+f)==git("rev-parse","--verify","HEAD:"+f),f
        records.append(dict(stage=stage,commit=rev,files=files));previous=rev
    put(OUT/"publication_stages.json",records)
    return records

if __name__=="__main__":render()
