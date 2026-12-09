"""Tie the preserved Git blobs to their chronological, pre-inference commits."""
import subprocess
from common6 import *
from freeze6 import FILES
REG="3b1fdf6105933a4b8c36b196e9caa3268672eb27"
FORMAL="bfc7dc77b2e509cc239cdf050b7e3197fc3d47ed"
def main():
    rel=HERE.relative_to(ROOT).as_posix()+"/"
    def git(*args):return subprocess.check_output(["git",*args],cwd=ROOT).decode().strip()
    assert git("rev-parse",REG+"^")==START and git("rev-parse",FORMAL+"^")==REG
    reg=git("diff-tree","--no-commit-id","--name-only","-r",REG).splitlines();assert all(p.startswith(rel) for p in reg)
    paths=[rel+n for n in FILES+["PROTOCOL.zh.md"]]+[rel+"outputs/"+n for n in ("decision_contrast_catalog.jsonl","learning_manifest.json","pilot_manifest.json","learning_freeze.json","decision_learning_trace.jsonl","decision_experience_bank.jsonl","bank_freeze.json","native_adapter_witness.json","decision_index.json.gz","model_runtime.json","formal_freeze.json")]
    stages=[dict(stage="learning_design_and_diagnostic_identities",commit=REG,files=sorted(reg)),dict(stage="bank_index_and_policy_before_test_dispatch",commit=FORMAL,files=sorted(paths))]
    for s in stages:
        for p in s["files"]:assert git("hash-object","--",p)==git("rev-parse",s["commit"]+":"+p)
    locked(OUT/"publication_stages.json",stages)
if __name__=="__main__":main()
