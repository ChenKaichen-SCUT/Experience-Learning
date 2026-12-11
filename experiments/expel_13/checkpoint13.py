"""Verify tag objects, tracked study sources, frozen reports, parameter blobs and E12 release files."""
from common13 import *

def calculate():
    records = {}
    for label, commit in TAGS.items():
        assert git("rev-parse", label + "^{commit}") == commit
        tag_bytes = subprocess.check_output(["git", "cat-file", "tag", label], cwd=ROOT)
        records[label] = dict(commit=commit, tag_object=git("rev-parse", label),
                              tag_content_sha256=sha(tag_bytes), tree=git("rev-parse", commit + "^{tree}"))
    assert fh(BANK) == BANK_SHA and fh(PARAM) == PARAM_SHA
    release = get(E[12] / "release_manifest.json")
    check_files(release["files"])
    for phase in (7, 9):
        path = E[phase].parent
        relevant = list(path.glob("*.py")) + list(path.glob("*.md")) + list(E[phase].glob("*REPORT.md")) + list(E[phase].glob("*INVESTIGATION.md"))
        relevant += list((E[phase] / "models").rglob("*.npz")) + [E[phase] / "release_manifest.json"]
        records[next(k for k in TAGS if k.startswith(f"expel-{phase}-"))]["original_files"] = files(relevant)
    paths = [E[7]/n for n in ("feature_config.json","trained_predictor_manifest.json","embeddings/inputs/manifest.json","feature_freeze.json","game_identities.json","split_manifest.json")]
    paths += [PARAM, BANK, E[12]/"release_manifest.json", E[12]/"retrieval_index_manifest.json",E[12]/"retrieval_index.jsonl.gz",E[12]/"action_memory_manifest.json", E[11]/"outcome_freeze.json",E[11]/"model_runtime.json",E[11]/"predictor_regression.json",E[1]/"final_rules_p1.json",E[6]/"native_adapter_witness.json",ROOT/"AGENTS.md"]
    memory = get(E[12] / "action_memory_manifest.json")
    assert (len(memory["learning_games"]),memory["conditions"],memory["exact_states"],memory["multi_action_states"],memory["multi_action_games"]) == (157,10036,8995,782,154)
    assert len(get(E[1]/"final_rules_p1.json")["rules"]) == 17
    return dict(base=BASE,tags=records,files=files(paths),expel12_release_sha256=fh(E[12]/"release_manifest.json"),
                expel12_verified_files=len(release["files"]),memory_sha256=BANK_SHA,risk_sha256=PARAM_SHA)

if __name__=="__main__":
    report=calculate()
    args=["git"]
    if len(sys.argv)>1:
        args+=["-c","http.https://github.com.proxy="+sys.argv[1]]
    data=subprocess.check_output(args+["ls-remote","origin",*["refs/tags/"+t+"*" for t in TAGS]],cwd=ROOT,text=True)
    refs={name:oid for oid,name in (s.split() for s in data.splitlines())}
    for t,v in report["tags"].items():
        assert refs["refs/tags/"+t]==v["tag_object"] and refs["refs/tags/"+t+"^{}"]==v["commit"]
    locked(OUT/"checkpoint_manifest.json",dict(**report,remote_refs=refs))
