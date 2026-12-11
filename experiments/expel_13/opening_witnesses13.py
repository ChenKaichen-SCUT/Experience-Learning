"""One traceable pair of identical visible opening texts per candidate opening."""
from collections import defaultdict
from common13 import *
from engineering.temporal import opening

def build():
    recorded=defaultdict(list)
    groups=[(E[1]/"cohort_audit_inputs.json","earlier_visible_tasks","visible_text"),(E[0]/"test_manifest.json","games","official_task"),
            (E[0]/"test_manifest.json","excluded","official_task"),(E[1]/"independent_manifest.json","games","official_task"),
            (E[1]/"independent_manifest.json","exclusions","official_task"),(E[4]/"independent_test_manifest.json","games","official_task"),
            (E[4]/"independent_test_manifest.json","exclusions","official_task"),(E[11]/"new_game_manifest.json","games","official_task")]
    for file,key,field in groups:
        for i,r in enumerate(get(file)[key]):
            if not r.get(field):continue
            text=r[field].rpartition("\n\n")[0]
            recorded[th(text)].append(dict(file=rel(file),array=key,index=i,task_id=r.get("task_id",r.get("alias")),game_id=r.get("game_id"),opening=text))
    old={r["game_id"]:r["reset"] for r in stream(E[10]/"discovery_resets.jsonl.gz")}
    new={(r["split"],r["game_id"]):r["reset"] for r in stream(OUT/"new_screen_receipts.jsonl.gz")}
    matches=defaultdict(list)
    for r in stream(OUT/"screened_inventory.jsonl.gz"):
        if "registered_opening" in r.get("reasons",[]):matches[r["opening_sha256"]].append(r)
    rows=[]
    for h,records in sorted(matches.items()):
        row=min(records,key=lambda r:tag([42,r["game_id"],r["split"]]))
        ref=min(recorded[h],key=lambda v:(v["file"],v["index"]))
        receipt=old[row["game_id"]] if row["reset_origin"]=="E10_screen_only" else new[row["split"],row["game_id"]]
        assert tag(receipt)==row["reset_sha256"] and opening(receipt)[1]==ref["opening"] and th(ref["opening"])==h
        rows.append(dict(opening_sha256=h,screened_games=len(records),historical=ref,
                         example={k:row[k] for k in ("game_id","path","split","task_type","reset_origin","reset_sha256")}))
    return rows
if __name__=="__main__":gzrows(OUT/"opening_overlap_witnesses.jsonl.gz",build())
