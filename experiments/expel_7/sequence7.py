"""Frozen ordering: embeddings, all training models, all blind predictions, then label evaluation."""
import argparse,subprocess
from common7 import *
from freezes import DIRS,seal
def main():
    p=argparse.ArgumentParser();p.add_argument("--runtime",type=Path,required=True);p.add_argument("--git",action="store_true");p.add_argument("--wait-encoding",action="store_true");a=p.parse_args()
    env=dict(os.environ,PYTHONUTF8="1",OMP_NUM_THREADS="4",OPENBLAS_NUM_THREADS="4",MKL_NUM_THREADS="4")
    native=dict(env,PYTHONPATH=os.pathsep.join(envpaths()+([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])))
    def run(n,*args,encoder=False):
        exe=str(a.runtime.resolve()) if encoder else sys.executable
        print("Run",n,*args,flush=True);subprocess.run([exe,"-u",str(HERE/n),*args],env=native if encoder else env,cwd=ROOT,check=True)
    for stage in ("inputs",*["fit_"+n for n in DIRS]):
        f=OUT/"embeddings"/stage/"manifest.json"
        if a.wait_encoding:
            while not f.exists():time.sleep(6)
        elif not f.exists():run("state_action_encoder.py",stage,encoder=True)
    seal("features",a.git)
    if not (OUT/"trained_predictor_manifest.json").exists():
        for n in DIRS:
            if not (OUT/"models"/n/"read_audit.json").exists():run("effect_predictor.py","fit",n)
    seal("models",a.git)
    if not (OUT/"prediction_freeze.json").exists():
        for n in DIRS:
            if not (OUT/"predictions"/n/"read_audit.json").exists():run("effect_predictor.py","predict",n)
    seal("forecasts",a.git)
    if not (OUT/"embeddings/N_feedback/manifest.json").exists():run("state_action_encoder.py","N_feedback",encoder=True)
    run("analyze_results.py");print("All offline predictions and evaluation completed.",flush=True)
if __name__=="__main__":main()
