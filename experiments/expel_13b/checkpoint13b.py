"""Verify the parent release, all three annotated milestones, and the one protocol change."""
from common13b import *

def audit_design():
    old = get(PARENT / "design.json")
    new = design()
    assert new["engineering_base"] == PARENT_REVISION
    assert {k:v for k,v in old.items() if k not in ("engineering_base","selection")} == {k:v for k,v in new.items() if k not in ("engineering_base","selection")}
    change = get(STUDY / "protocol_change.json")
    assert change == dict(previous_protocol="ExpeL-13",changed_condition="registered_opening",old_behavior="reject",new_behavior="record_only",algorithm_changed=False,
                          previous_design_sha256=fh(PARENT/"design.json"),design_sha256=fh(STUDY/"design.json"),
                          previous_protocol_sha256=fh(PARENT/"PROTOCOL.zh.md"),protocol_sha256=fh(STUDY/"PROTOCOL.zh.md"))
    assert (STUDY/"resolved_config.yaml").read_text(encoding="utf8").splitlines()[1:] == (PARENT/"resolved_config.yaml").read_text(encoding="utf8").splitlines()[1:]

def checkpoint(remote=True):
    audit_design()
    assert not git("diff","--name-only",PARENT_REVISION,"HEAD","--",rel(PARENT))
    release=get(OLD/"release_manifest.json");check_files(release["files"])
    assert git("rev-parse",PARENT_REVISION+":"+rel(OLD/"release_manifest.json"))==git("hash-object",str(OLD/"release_manifest.json"))
    for record in get(OLD/"milestone_source_hashes.json").values():check_files(record["files"])
    assert fh(PARAM)==PARAM_SHA and fh(BANK)==BANK_SHA and fh(E[12]/"retrieval_index.jsonl.gz")==INDEX_SHA
    if remote:
        cli=["git"]
        if os.environ.get("EXPEL_GIT_PROXY"):cli+=["-c","http.https://github.com.proxy="+os.environ["EXPEL_GIT_PROXY"]]
        refs=subprocess.check_output(cli+["ls-remote","origin",*["refs/tags/"+t+"*" for t in TAGS]],cwd=ROOT,text=True)
        refs={k:h for h,k in (s.split() for s in refs.splitlines())}
    else:refs=get(OUT/"checkpoint_manifest.json")["milestone_refs"]
    for key,commit in TAGS.items():
        assert refs["refs/tags/"+key+"^{}"]==commit and git("rev-parse",key+"^{commit}")==commit and refs["refs/tags/"+key]==git("rev-parse",key)
    replay=old_verification()
    assert (replay["verified_catalog"],replay["verified_screen"],replay["registered_games"],replay["primary_evaluable"],replay["archived_M2"],replay["archived_retrievals"],replay["archived_requests"],replay["historical_B_replacements"],replay["historical_C_replacements"])==(3753,3489,0,False,3795,15,30,2,6)
    fs=[OLD/n for n in ("release_manifest.json","checkpoint_manifest.json","milestone_source_hashes.json","screened_inventory.jsonl.gz","new_screen_receipts.jsonl.gz","official_identity_index.jsonl.gz","identity_audit.json","official_catalog_audit.json","coverage_diagnostics.json","formal_evaluation_freeze.json","new_game_manifest.json","historical_joint_replay.json","metrics_summary.json")]
    fs+=[PARAM,BANK,E[12]/"retrieval_index.jsonl.gz",E[12]/"release_manifest.json",E[10]/"discovery_resets.jsonl.gz"]
    return dict(engineering_base=PARENT_REVISION,milestone_refs=refs,parent_verification=replay,files=files(fs),
                protocol_change=get(STUDY/"protocol_change.json"),parent_release_files=len(release["files"]))

if __name__=="__main__":locked(OUT/"checkpoint_manifest.json",checkpoint())
