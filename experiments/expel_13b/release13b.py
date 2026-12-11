"""Publication manifest anchored to prospectively committed admission, settings and actual terminal receipts."""
from common13b import *

STAGES=(("protocol",("protocol_change.json","design.json","PROTOCOL.zh.md","reselect13b.py")),
        ("roster",("outputs/new_game_manifest.json","outputs/new_resets.json.gz","outputs/identity_audit.json")),
        ("pre-execution",("outputs/formal_evaluation_freeze.json","outputs/integration_protocol_tests.json","outputs/native_replay_reference.json")),
        ("observed outcomes",("outputs/outcome_freeze.json","outputs/collection_runs.jsonl","outputs/attempt_times.jsonl")))

def inventory():
    dest=OUT/"release_manifest.json"
    return files(p for p in STUDY.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=dest)

def check():
    release=get(OUT/"release_manifest.json")
    assert release["files"]==inventory() and release["parent"]==PARENT_REVISION
    assert not git("diff","--name-only",PARENT_REVISION,"HEAD","--",rel(PARENT))
    prev=PARENT_REVISION
    for stage,(label,names) in zip(release["stages"],STAGES,strict=True):
        paths=[rel(STUDY/n) for n in names]
        assert stage["milestone"]==label and stage["files"]==paths
        commit=stage["commit"]
        git("merge-base","--is-ancestor",prev,commit);git("merge-base","--is-ancestor",commit,"HEAD")
        assert prev!=commit and all(git("rev-parse",commit+":"+f)==git("hash-object",str(ROOT/f)) for f in paths)
        prev=commit
    assert all(n.startswith("experiments/expel_13b/") for n in git("diff","--name-only",PARENT_REVISION,"HEAD").splitlines())

def create():
    stages=[]
    for label,names in STAGES:
        paths=[rel(STUDY/n) for n in names]
        commit=git("log","--diff-filter=A","-1","--format=%H","--",paths[0])
        stages.append(dict(milestone=label,commit=commit,files=paths))
    put(OUT/"release_manifest.json",dict(parent=PARENT_REVISION,milestones=TAGS,stages=stages,files=inventory()))
    check()
