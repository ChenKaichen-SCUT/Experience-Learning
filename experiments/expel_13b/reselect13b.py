"""Rebuild the full admission table from closed receipts, before any model or environment action."""
import ast
import base64
import re
from collections import Counter,defaultdict
from types import SimpleNamespace
from zipfile import ZipFile
from common13b import *
from cohort13 import IDENTITY,prior,semantic_key,eligible_order
from engineering.temporal import opening

REASONS=("registered_opening","original_example_opening","registered_full_visible_text","registered_semantic_room_goal","original_example_task")
METADATA="static_match_metadata.jsonl.gz"

def static_material():
    groups=defaultdict(dict)
    for d in get(E[0]/"retrieval_catalog.json")["docs"]:
        for r in d["trajectories"]:
            if r["id"].startswith("static/"):
                _,family,i=r["id"].split("/")
                groups[family][int(i)]=d["task"]+"\n"+r["trajectory"]
    examples={f:[v[i] for i in range(len(v))] for f,v in groups.items()}
    rooms={s.splitlines()[0] for ex in examples.values() for s in ex}
    assert len(examples)==6 and all(len(v)==2 for v in examples.values())
    assert sorted(map(th,rooms))==get(OLD/"identity_audit.json")["static_openings"]
    path=E[0].parent/"data.py"
    node=next(n for n in ast.parse(path.read_bytes()).body if getattr(n,"name",None)=="static_matches")
    scope=dict(official=SimpleNamespace(alf=SimpleNamespace(FEWSHOTS=examples)),re=re)
    exec(compile(ast.Module([node],[]),str(path),"exec"),scope)
    return rooms,scope["static_matches"]

def metadata(archive_dir):
    rooms,_=static_material()
    official={(r["split"],r["path"]):r for r in stream(OLD/"official_identity_index.jsonl.gz")}
    lock=get(ROOT/"protocol/alf0/data.lock.json")["archives"][0]
    p=Path(archive_dir)/lock["url"].split("/")[-1]
    assert fh(p)==lock["sha256"]
    rows=[]
    with ZipFile(p) as source:
        for game in stream(OLD/"screened_inventory.jsonl.gz"):
            if game.get("official_task","").rpartition("\n\n")[0] not in rooms:continue
            split,path=game["split"],game["path"]
            b=source.read("json_2.1.1/"+split+"/"+path.rsplit("/",1)[0]+"/traj_data.json")
            assert sha(b)==official[split,path]["metadata_sha256"]==game["metadata_sha256"]
            rows.append(dict(split=split,game_id=game["game_id"],metadata_sha256=sha(b),raw_base64=base64.b64encode(b).decode()))
    return rows

def rebuild():
    previous,rooms,full,sem=prior()
    historical=get(OLD/"identity_audit.json")
    assert historical["historical_field_hashes"]=={k:tag(sorted(s)) for k,s in previous.items()}
    static_rooms,static_matches=static_material()
    rawmeta={(r["split"],r["game_id"]):r for r in stream(OUT/METADATA)}
    old_ten=get(E[10]/"new_game_manifest.json")
    locations={r["game_id"]:(r["split"],r["path"]) for r in old_ten["screened"]}
    oldreceipts={(locations[r["game_id"]][0],r["game_id"]):r for r in stream(E[10]/"discovery_resets.jsonl.gz")}
    newreceipts={(r["split"],r["game_id"]):r for r in stream(OLD/"new_screen_receipts.jsonl.gz")}
    official={(r["split"],r["path"]):r for r in stream(OLD/"official_identity_index.jsonl.gz")}
    order=lines(OLD/"screened_inventory.jsonl.gz")
    assert len(official)==len(order)==3753 and len({(r["split"],r["path"]) for r in order})==len(order)
    source_games=get(E[12]/"action_memory_manifest.json")["learning_games"]
    bank_openings=defaultdict(set)
    for row in stream(BANK):bank_openings[th(row["initial_observation"])].add(row["source_game_id"])
    assert len(source_games)==157 and set(source_games)==set.union(*bank_openings.values())<=previous["game_id"]
    candidates=[];census=[];resets={};by_origin=Counter();excluded=Counter();static_used=set()
    for old in order:
        split,path,gid=old["split"],old["path"],old["game_id"]
        idrow=official[split,path]
        assert idrow["game_id"]==gid==th(path)
        matched=[k for k in IDENTITY if idrow[k] in previous[k]]
        if matched:
            assert old["status"]=="registered_identity"
            census.append(dict(**idrow,original_status=old["status"],matched_fields=matched,original_exclusion_reasons=["registered_identity"],
                revised_exclusion_reasons=["registered_identity"],historical_opening_overlap=None,eligible_under_original_protocol=False,eligible_under_revised_protocol=False))
            continue
        assert old["status"] in ("eligible","excluded_after_reset") and all(old[k]==idrow[k] for k in IDENTITY)
        origin=old["reset_origin"];key=split,gid
        assert origin in ("E10_screen_only","E13_screen_only")
        if origin=="E10_screen_only":
            assert locations[gid]==(split,path)
            receipt=oldreceipts[key]
        else:receipt=newreceipts[key]
        reply=receipt["reset"]
        assert tag(reply)==receipt["sha256"]==old["reset_sha256"] and reply["game_id"]==gid and not (reply["done"] or reply["won"])
        by_origin[origin]+=1;resets[key]=reply
        goal,room=opening(reply);task=room+"\n\n"+goal
        assert task==old["official_task"] and th(room)==old["opening_sha256"]
        example=False
        if room in static_rooms:
            r=rawmeta[key];b=base64.b64decode(r["raw_base64"])
            assert sha(b)==r["metadata_sha256"]==idrow["metadata_sha256"]
            example=bool(static_matches(task,json.loads(b),old["task_type"]));static_used.add(key)
        flags=(room in rooms,room in static_rooms,task in full,semantic_key(path,task) in sem,example)
        reasons=[reason for reason,flag in zip(REASONS,flags,strict=True) if flag]
        assert reasons==old["reasons"] and set(old["reasons"])<=set(REASONS) and (old["status"]=="eligible")==bool(not reasons)
        revised=[reason for reason in reasons if reason!="registered_opening"]
        excluded.update(revised)
        game={k:v for k,v in old.items() if k not in ("status","reasons","reset_origin")}
        census.append(dict(**game,reset_origin=origin,original_status=old["status"],original_exclusion_reasons=reasons,revised_exclusion_reasons=revised,
                          historical_opening_overlap=flags[0],eligible_under_original_protocol=not reasons,eligible_under_revised_protocol=not revised))
        if not revised:candidates.append(game)
    assert static_used==set(rawmeta) and dict(by_origin)==historical["reset_counts"]
    quota=get(OLD/"new_game_manifest.json")["quota"]
    chosen,result_quota=eligible_order(candidates,quota)
    assert quota==result_quota
    for g in chosen:
        assert not any(g[k] in previous[k] for k in IDENTITY) and g["game_id"] not in source_games
        g.update(historical_opening_overlap=g["opening_sha256"] in historical["historical_openings"],
                 learning_games_with_same_opening=sorted(bank_openings.get(g["opening_sha256"],set())))
    for k in IDENTITY:assert len({g[k] for g in chosen})==len(chosen)
    assert len({g["official_task"] for g in chosen})==len({semantic_key(g["path"],g["official_task"]) for g in chosen})==len(chosen)
    roster=dict(count=len(chosen),eligible_count=len(candidates),quota=quota,games=chosen,seed=42,design_sha256=fh(STUDY/"design.json"))
    saved={g["task_id"]:resets[g["split"],g["game_id"]] for g in chosen}
    openings=Counter(g["opening_sha256"] for g in chosen)
    diagnostics=dict(inventory=len(order),prior_identity=len(order)-len(resets),prior_reset_receipts=len(resets),original_eligible=0,
        reasons_after_revision=dict(excluded),excluded_union=len(resets)-len(candidates),eligible=len(candidates),origins=dict(by_origin),
        original_opening_overlaps=sum(r["historical_opening_overlap"] is True for r in census),eligible_by_family=dict(Counter(r["task_type"] for r in candidates)),
        eligible_by_split=dict(Counter(r["split"] for r in candidates)),eligible_distinct_openings=len({r["opening_sha256"] for r in candidates}),
        selected=len(chosen),selected_by_family=dict(Counter(g["task_type"] for g in chosen)),selected_by_split=dict(Counter(g["split"] for g in chosen)),
        selected_opening_multiplicity=dict(openings),selected_distinct_openings=len(openings),
        selected_historical_opening_overlaps=sum(g["historical_opening_overlap"] for g in chosen),
        selected_learning_opening_overlaps=sum(bool(g["learning_games_with_same_opening"]) for g in chosen),
        learning_games=len(source_games),learning_distinct_openings=len(bank_openings),selected_learning_game_identity_overlaps=0,new_screening_resets=0)
    return census,roster,saved,diagnostics

def audit_fields():
    deps=[OLD/n for n in ("screened_inventory.jsonl.gz","new_screen_receipts.jsonl.gz","official_identity_index.jsonl.gz","identity_audit.json","official_catalog_audit.json","coverage_diagnostics.json","formal_evaluation_freeze.json")]
    deps += [E[10]/"discovery_resets.jsonl.gz",E[10]/"new_game_manifest.json",E[0]/"retrieval_catalog.json",E[0].parent/"data.py",BANK,E[12]/"action_memory_manifest.json",PARENT/"cohort13.py"]
    deps += [ROOT/p for p in get(OLD/"identity_audit.json")["source_files"]]
    return dict(source_files=files(deps),files=files(OUT/p for p in (METADATA,"revised_screening_inventory.jsonl.gz","new_game_manifest.json","new_resets.json.gz","revised_coverage_diagnostics.json")),
                historical_field_hashes=get(OLD/"identity_audit.json")["historical_field_hashes"],changed_reasons=["registered_opening"],
                reset_counts={"E10_screen_only":1409,"E13_screen_only":2080,"E13B_screen_only":0},screen_Qwen=0,screen_actions=0)

def prepare():
    tic=time.perf_counter()
    gzrows(OUT/METADATA,metadata(ROOT/".local/alf0/archives"))
    rows,roster,saved,diagnostics=rebuild()
    gzrows(OUT/"revised_screening_inventory.jsonl.gz",rows)
    locked(OUT/"new_game_manifest.json",roster);zipped(OUT/"new_resets.json.gz",saved)
    locked(OUT/"revised_coverage_diagnostics.json",diagnostics)
    locked(OUT/"identity_audit.json",audit_fields())
    if not (OUT/"screen_time.json").exists():put(OUT/"screen_time.json",dict(seconds=time.perf_counter()-tic))
    print(json.dumps({k:v for k,v in diagnostics.items() if k!="selected_opening_multiplicity"},sort_keys=True))

if __name__=="__main__":prepare()
