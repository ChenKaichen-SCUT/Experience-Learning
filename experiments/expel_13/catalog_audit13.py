"""Compare the frozen native inventory and identities with the three original ALFWorld ZIP archives."""
import argparse
import re
from contextlib import ExitStack
from zipfile import ZipFile
from common13 import *
from cohort13 import IDENTITY, prior

def extract(archive_dir):
    lock=get(ROOT/"protocol/alf0/data.lock.json")
    assert fh(ROOT/"protocol/alf0/data.lock.json")==get(ROOT/"protocol/alf1/environment.lock.json")["data_lock"]
    screened={(r["split"],r["path"]):r for r in stream(OUT/"screened_inventory.jsonl.gz")}
    prior_ids=prior()[0]
    verified=[];digests={}
    with ExitStack() as stack:
        members={}
        for source,role in zip(lock["archives"],("meta","initial","game"),strict=True):
            name=source["url"].rsplit("/",1)[1]
            p=Path(archive_dir)/name
            assert p.stat().st_size==source["bytes"] and fh(p)==source["sha256"]
            digests[name]=source["sha256"]
            members[role]=stack.enter_context(ZipFile(p))
        for member in sorted(members["game"].namelist()):
            parts=member.split("/")
            if len(parts)<4 or parts[0]!="json_2.1.1" or parts[1] not in ("train","valid_train") or parts[-1]!="game.tw-pddl":continue
            split=parts[1];path="/".join(parts[2:]);folder=member.rsplit("/",1)[0]
            raw_game=members["game"].read(member)
            raw_initial=members["initial"].read(folder+"/initial_state.pddl")
            raw_meta=members["meta"].read(folder+"/traj_data.json")
            clean=re.sub(r";[^\n]*","",raw_initial.decode("utf8").lower())
            facts=clean.split("(:init",1)[1].split("(:goal",1)[0]
            atoms=sorted(" ".join(f.split()) for f in re.findall(r"\(([^()]+)\)",facts))
            row=dict(path=path,split=split,game_id=th(path),game_sha256=sha(raw_game),initial_sha256=sha(raw_initial),metadata_sha256=sha(raw_meta),
                     initial_goal_fingerprint=tag([path.split("/")[0].rsplit("-",1)[0].lower(),atoms]))
            old=screened[split,path]
            if old["status"]=="registered_identity":assert any(row[k] in prior_ids[k] for k in IDENTITY)
            elif old["status"]!="outside_native_eligibility":assert all(row[k]==old[k] for k in IDENTITY)
            verified.append(row)
    assert {(r["split"],r["path"]) for r in verified}==set(screened)
    return verified,dict(archive_sha256=digests,archive_lock=fh(ROOT/"protocol/alf0/data.lock.json"),game_triplets=len(verified),
                         member_index_sha256=tag(verified),identity_fields=list(IDENTITY),scope="All game, initial PDDL and metadata bytes from the three original locked ZIPs")

def verify_index():
    index=lines(OUT/"official_identity_index.jsonl.gz");meta=get(OUT/"official_catalog_audit.json")
    assert meta["game_triplets"]==len(index) and tag(index)==meta["member_index_sha256"]
    rows={(r["split"],r["path"]):r for r in stream(OUT/"screened_inventory.jsonl.gz")}
    assert set(rows)=={(r["split"],r["path"]) for r in index}
    old=prior()[0]
    for r in index:
        q=rows[r["split"],r["path"]]
        if q["status"]=="registered_identity":assert any(r[k] in old[k] for k in IDENTITY)
        elif q["status"]!="outside_native_eligibility":assert all(r[k]==q[k] for k in IDENTITY)
    return len(index)

if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--archives",default=str(ROOT/".local/alf0/archives"))
    args.add_argument("--record",action="store_true")
    a=args.parse_args()
    rows,result=extract(a.archives)
    if a.record:
        gzrows(OUT/"official_identity_index.jsonl.gz",rows)
        locked(OUT/"official_catalog_audit.json",result)
    else:
        assert rows==lines(OUT/"official_identity_index.jsonl.gz") and result==get(OUT/"official_catalog_audit.json")
    print("Official archive identity triplets",verify_index())
