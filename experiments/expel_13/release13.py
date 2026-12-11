from common13 import *

def main():
    milestones=[("tag and frozen algorithms",["outputs/checkpoint_manifest.json","design.json","online_joint.py"]),
                ("identity selection algorithm",["cohort13.py"]),
                ("independent native online runner",["online_run13.py","resolved_config.yaml"]),
                ("complete identity screening and roster",["outputs/identity_audit.json","outputs/new_game_manifest.json","outputs/new_resets.json.gz","outputs/coverage_diagnostics.json"]),
                ("engineering regression",["outputs/integration_protocol_tests.json","outputs/predictor_regression.json","outputs/retrieval_regression.json"]),
                ("formal configuration",["outputs/formal_evaluation_freeze.json","outputs/historical_joint_replay.json"]),
                ("formal outcome seal",["outputs/outcome_freeze.json","outputs/collection_runs.jsonl"])]
    stages=[]
    for label,ns in milestones:
        fs=[rel(HERE/n) for n in ns]
        h=git("log","--diff-filter=A","-1","--format=%H","--",fs[0])
        assert len(h)==40 and all(git("rev-parse",h+":"+n)==git("hash-object",str(ROOT/n)) for n in fs)
        stages.append(dict(milestone=label,commit=h,files=fs))
    path=OUT/"release_manifest.json"
    put(path,dict(base=BASE,tags=TAGS,stages=stages,files=files(p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=path)))

if __name__=="__main__":main()
