"""Shared storage, strict endpoint roles and native runtime selection."""
import os,sys,json,gzip,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[1]
E=[HERE.parent/f"expel_{i}"/"outputs" for i in range(10)]
sys.path[1:1]=[str(E[i].parent) for i in (9,7)]
from common7 import tag,th,fh,pack,raw,put,get,gzrows,csvrows,csvout,lines,locked,envpaths
OUT=Path(os.environ.get("EXPEL10_OUT",HERE/"outputs")).resolve()
WORK=Path(os.environ.get("EXPEL10_WORK",ROOT/".local/expel10")).resolve()
BASE="9929df5e80cd8560e5cc79cdc4dee1ea0c30be55"
MILE={"expel-7-action-effect-v1":"55c97fa57e674375f5d7d40b513af867ed719dfe","expel-9-task-progress-v1":BASE}
MODELS=[E[7]/"models/UV_N/M2/parameters.npz",E[9]/"models/UV_N/progress.npz",E[9]/"models/UV_N/state.npz"]
def runtime():
    sys.path.extend(envpaths());sys.path.append(str(E[6].parent))
    import shared4,world4
    WORK.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
    shared4.WORK=world4.WORK=WORK;shared4.OUT=OUT
    return shared4.configure()
def git(*args): return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()
def jl(p,rows):raw(p,b"".join(pack(x)+b"\n" for x in rows))
def append(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("ab") as f:f.write(pack(x)+b"\n");f.flush();os.fsync(f.fileno())
def zipped(p,x):raw(p,gzip.compress(pack(x),mtime=0))
def unz(p):return json.loads(gzip.decompress(p.read_bytes()))
def stream(p):
    with (gzip.open if p.suffix==".gz" else open)(p,"rb") as f:
        for line in f:
            if line.strip(): yield json.loads(line)
def rel(p):return p.relative_to(ROOT).as_posix()

