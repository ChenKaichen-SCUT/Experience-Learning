"""ExpeL-7 paths, canonical serialization and sealed artifacts. Pure offline tools."""
import csv,gzip,hashlib,io,json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];E=[ROOT/"experiments"/f"expel_{i}"/"outputs" for i in range(7)]
OUT=Path(os.environ.get("EXPEL7_OUT",HERE/"outputs")).resolve();WORK=Path(os.environ.get("EXPEL7_WORK",ROOT/".local/expel7")).resolve()
START="4fc215c08599c21dc95daaba0e8e9f7c2d332894"
def pack(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def tag(v):return sha(pack(v))
def th(s):return sha(s.encode())
def fh(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def raw(p,b):
    p=Path(p);p.parent.mkdir(exist_ok=True,parents=True);q=p.with_name(p.name+".tmp");q.write_bytes(b);os.replace(q,p)
def put(p,x):raw(p,(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode())
def get(p):return json.loads(Path(p).read_bytes())
def objgz(p):return json.loads(gzip.decompress(Path(p).read_bytes()))
def lines(p):
    op=gzip.open if p.suffix==".gz" else open
    with op(p,"rb") as f:return [json.loads(s) for s in f if s.strip()]
def gzrows(p,rows):
    p.parent.mkdir(exist_ok=True,parents=True);q=p.with_name(p.name+".tmp")
    with q.open("wb") as outer,gzip.GzipFile(fileobj=outer,filename="",mode="wb",compresslevel=6,mtime=0) as f:
        for r in rows:f.write(pack(r)+b"\n")
    os.replace(q,p)
def csvrows(p):
    with p.open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))
def csvout(p,rs):
    b=io.StringIO(newline="");w=csv.DictWriter(b,fieldnames=list(rs[0]),lineterminator="\n");w.writeheader();w.writerows(rs);raw(p,b.getvalue().encode())
def locked(p,x):
    if p.exists():assert get(p)==x,p
    else:put(p,x)
def rel(p):return p.relative_to(ROOT).as_posix()
def envpaths():return [str(ROOT/q) for q in ("experiments/expel_4","experiments/expel_1","scripts",".local/fd2/extras",".local/fd6/deps",".local/expel0/deps")]
