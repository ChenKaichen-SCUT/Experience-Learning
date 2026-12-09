"""Serialization and paths for the offline experiment. Only the parent creates files."""
from pathlib import Path
import csv
import gzip
import hashlib
import io
import json
import os

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TWO = HERE.parent / "expel_2" / "outputs"
ONE = HERE.parent / "expel_1" / "outputs"
ZERO = HERE.parent / "expel_0" / "outputs"
OUT = Path(os.environ.get("EXPEL3_OUT", HERE / "outputs")).resolve()
WORK = Path(os.environ.get("EXPEL3_WORK", ROOT / ".local/expel3")).resolve()
START = "694a715b55066e20961d3ec5fe9dc211f9b75211"


def pack(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tag(x):
    return sha(pack(x))


def fh(p):
    return sha(p.read_bytes())


def raw(p,b):
    p.parent.mkdir(exist_ok=True, parents=True)
    q=p.with_name(p.name+".tmp")
    q.write_bytes(b)
    os.replace(q,p)


def get(p):
    return json.loads(p.read_bytes())


def put(p,x):
    raw(p,(json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode())


def jl(p):
    return [json.loads(s) for s in p.read_bytes().splitlines() if s]


def dumpjl(p,xs):
    raw(p,b"".join(pack(x)+b"\n" for x in xs))


def gz(p,x):
    raw(p,gzip.compress(pack(x),mtime=0))


def ungz(p):
    return json.loads(gzip.decompress(p.read_bytes()))


def csvrows(p):
    with p.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def csvout(p,rows):
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    raw(p,buf.getvalue().encode())


def rel(p):
    return p.relative_to(ROOT).as_posix()
