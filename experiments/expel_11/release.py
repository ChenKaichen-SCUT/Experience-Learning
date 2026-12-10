from common11 import *
def main():
    subjects=[
        ("Register ExpeL-11 risk intervention, fixed cohort and outcome criteria",["design.json","outputs/checkpoint_manifest.json","outputs/new_game_manifest.json"]),
        ("Freeze risk-only prediction, adaptive thresholds and native history handling",["evaluate_agent.py","risk_intervention.py","risk_predictor.py","alternative.py","actor_adapter.py"]),
        ("Verify frozen risk scores and native intervention boundaries before new games",["outputs/predictor_regression.json","outputs/intervention_protocol_tests.json","protocol_tests.py"]),
        ("Seal independent ExpeL-11 formal configuration before A and B",["outputs/formal_evaluation_freeze.json"]),
        ("Seal all 64 actual ExpeL-11 paths before outcome analysis",["outputs/outcome_freeze.json"])]
    logs=git("log","--format=%H%x09%s",BASE+"..HEAD").splitlines()
    stages=[dict(stage="ExpeL-10 immutable base",commit=BASE,unchanged_files=[])]
    for n,fs in subjects:
        hits=[s.split("\t")[0] for s in logs if s.split("\t",1)[1]==n];assert len(hits)==1,n
        files=[rel(HERE/f) for f in fs];assert all(git("hash-object",str(ROOT/f))==git("rev-parse",hits[0]+":"+f) for f in files)
        stages.append(dict(stage=n,commit=hits[0],unchanged_files=files))
    files={rel(p):fh(p) for p in sorted(HERE.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}
    put(OUT/"release_manifest.json",dict(stages=stages,files=files,count=len(files),base=BASE))
if __name__=="__main__":main()
