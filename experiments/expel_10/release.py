"""Seal checked artifacts without hashing the manifest into itself."""
from common10 import *
def stage():
    stages=get(OUT/"stage_commits.json")
    for rec in stages:
        h=rec["commit"];assert git("rev-parse",h+"^{commit}")==h
        for name in rec.get("unchanged_files",[]):
            assert git("rev-parse",h+":"+name)==git("hash-object",str(ROOT/name))
    for a,b in zip(stages,stages[1:]):git("merge-base","--is-ancestor",a["commit"],b["commit"])
def release():
    stage();files={rel(p):fh(p) for p in sorted(HERE.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}
    put(OUT/"release_manifest.json",dict(files=files,count=len(files),hash="SHA-256",protocol_base=BASE))
if __name__=="__main__":release()

