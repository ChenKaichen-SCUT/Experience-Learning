"""Bind preregistration and frozen excerpt receipts to their immutable Git objects."""
import subprocess
from common5 import *
def render():
    def g(*s):return subprocess.check_output(["git",*s],cwd=ROOT,text=True).strip()
    base=HERE.relative_to(ROOT).as_posix()+"/";prev=START;rs=[]
    stages=[("pilot_design_and_inputs","outputs/design_freeze.json",["PROTOCOL.zh.md","design.json","common5.py","prepare_pilot.py","extract_local_experience.py","extractor_prompt.txt","evaluate_local.py","sequence5.py","resolved_config.yaml","outputs/design_freeze.json","outputs/pilot_manifest.json","outputs/extraction_requests.jsonl"]),
            ("pilot_excerpts_before_continuations","outputs/extraction_freeze.json",["outputs/extraction_freeze.json","outputs/extraction_results.jsonl","outputs/local_experiences.jsonl","outputs/execution_plan.json","outputs/model_runtime.json"])]
    if get(OUT/"metrics_summary.json")["advance"]:
        stages.append(("reserve_excerpts_before_continuations","outputs/reserve/extraction_freeze.json",["outputs/reserve/"+n for n in ("extraction_freeze.json","extraction_results.jsonl","local_experiences.jsonl","execution_plan.json","extraction_requests.jsonl")]))
    for stage,anchor,files in stages:
        commits=g("log","--diff-filter=A","--format=%H","--",base+anchor).splitlines();assert len(commits)==1;rev=commits[0];assert rev!=prev
        g("merge-base","--is-ancestor",prev,rev);g("merge-base","--is-ancestor",rev,"HEAD")
        fs=[base+x for x in files]
        for f in fs:assert g("rev-parse",rev+":"+f)==g("rev-parse","HEAD:"+f)
        rs.append(dict(stage=stage,commit=rev,files=fs));prev=rev
    put(OUT/"publication_stages.json",rs)
if __name__=="__main__":render()
