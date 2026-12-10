"""Immutable historical inputs and isolated ExpeL-11 storage."""
import os,sys,json,gzip,time,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];E=[HERE.parent/f"expel_{i}"/"outputs" for i in range(11)]
sys.path[1:1]=[str(E[i].parent) for i in (7,10)]
from common7 import tag,th,sha,fh,pack,raw,put,get,gzrows,csvrows,csvout,lines,locked,envpaths
from common10 import jl,append,zipped,unz,stream,rel,git,MILE
OUT=Path(os.environ.get("EXPEL11_OUT",HERE/"outputs")).resolve()
WORK=Path(os.environ.get("EXPEL11_WORK",ROOT/".local/expel11")).resolve()
BASE="42df4bd4b3d94cfd9fea278e317a8d5a81f536ad"
MP=E[7]/"models/UV_N/M2/parameters.npz"
RISK_SHA="e400e7ddfcf030e867dfa8f2bcf8d016f9e54e42e68605b176049bf398c80323"
GAME_SHA="6aaeb3580a9e67cbe9913604ab70a2f386bd5709d13d903b70f25996dc159f91"
RESET_SHA="a699f921337ec279ef52f449c565491a6d0ff8ab43f3b54897d7e2a700b43721"
def runtime():
    sys.path.extend(envpaths());sys.path.append(str(E[6].parent))
    import shared4,world4
    WORK.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
    shared4.WORK=world4.WORK=WORK;shared4.OUT=OUT
    return shared4.configure()
def blob_at(ref,p):return subprocess.check_output(["git","show",ref+":"+rel(p)],cwd=ROOT)
