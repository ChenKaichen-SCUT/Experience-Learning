from common13b import *
from reselect13b import rebuild,audit_fields

def verify():
    audit=get(OUT/"identity_audit.json")
    check_files(audit["source_files"]);check_files(audit["files"])
    assert audit==audit_fields()
    rows,roster,resets,coverage=rebuild()
    assert rows==lines(OUT/"revised_screening_inventory.jsonl.gz") and roster==get(OUT/"new_game_manifest.json")
    assert coverage==get(OUT/"revised_coverage_diagnostics.json") and resets==unz(OUT/"new_resets.json.gz")
    return coverage
if __name__=="__main__":print("Verified roster",verify()["selected"])
