"""Location of immutable sources and canonical content-addressed ExpeL-9 artifacts."""
import os
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(1,str(ROOT/"experiments/expel_7"))
import common7 as c7
from common7 import pack,sha,th,tag,fh,raw,put,get,lines,gzrows,csvrows,csvout

E7=ROOT/"experiments/expel_7/outputs"
E8=ROOT/"experiments/expel_8/outputs"
OUT=Path(os.environ.get("EXPEL9_OUT",HERE/"outputs")).resolve()
BASE="0885b99b4aa573957b8d6a3f7157526936c859f2"
TAG="expel-7-action-effect-v1"
OLD="55c97fa57e674375f5d7d40b513af867ed719dfe"
REMOTE="https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
SPLITS=("UV_N","U_V","V_U")
assert c7.OUT==E7
def hashes(folder,names):return {n:fh(folder/n) for n in sorted(names)}
def check(folder,d):
    for n,h in d.items():
        if fh(folder/n)!=h:raise ValueError("Artifact mismatch: "+str(folder/n))
def unique_dict(rows,key):
    d={r[key]:r for r in rows}
    assert len(rows)==len(d)
    return d
