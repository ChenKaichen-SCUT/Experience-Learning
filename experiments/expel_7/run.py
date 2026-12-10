"""Public entry points. The default verification never loads Qwen, a game engine or native MPNet."""
import argparse,subprocess
from common7 import *
def main():
    p=argparse.ArgumentParser();p.add_argument("stage",choices=("engineering","build","sequence","analyze","encoder-audit","report","verify"));p.add_argument("--runtime",type=Path,default=ROOT/".local/fd2/env/Scripts/python.exe");p.add_argument("--full",action="store_true");p.add_argument("--record",action="store_true");p.add_argument("--git",action="store_true")
    a=p.parse_args();env=dict(os.environ,PYTHONUTF8="1",OPENBLAS_NUM_THREADS="4",OMP_NUM_THREADS="4",MKL_NUM_THREADS="4")
    def run(s,*args,native=False):subprocess.run([str(a.runtime.resolve()) if native else sys.executable,"-u",str(HERE/s),*args],cwd=ROOT,env=dict(env,PYTHONPATH=os.pathsep.join(envpaths())) if native else env,check=True)
    if a.stage=="engineering":
        run("engineering/test_review_parser.py");run("engineering/test_temporal_boundary.py")
    if a.stage=="build":
        run("build_transition_dataset.py");run("split_transitions.py")
        from state_action_encoder import configuration
        put(OUT/"feature_config.json",configuration())
    if a.stage=="sequence":
        from freezes import seal,DIRS
        for k in ("inputs",*["fit_"+s for s in DIRS]):
            if not (OUT/"embeddings"/k/"manifest.json").exists():run("state_action_encoder.py",k,native=True)
        seal("features",a.git)
        for n in DIRS:
            if not (OUT/"models"/n/"read_audit.json").exists():run("effect_predictor.py","fit",n)
        seal("models",a.git)
        for n in DIRS:
            if not (OUT/"predictions"/n/"read_audit.json").exists():run("effect_predictor.py","predict",n)
        seal("forecasts",a.git)
        if not (OUT/"embeddings/N_feedback/manifest.json").exists():run("state_action_encoder.py","N_feedback",native=True)
        run("write_evaluation.py")
    if a.stage=="analyze":run("write_evaluation.py")
    if a.stage=="encoder-audit":run("native_audit.py",*(["--full"] if a.full else []),*(["--record"] if a.record else []),native=True)
    if a.stage=="report":run("case_witnesses.py");run("figure7.py");run("report7.py")
    if a.stage=="verify":run("verify.py",*(["--full"] if a.full else []))
if __name__=="__main__":main()
