"""Recalculate admissibility and allocation from the public historical registries and every original reset."""
from collections import Counter
from common13 import *
from cohort13 import prior, semantic_key, eligible_order, IDENTITY
from engineering.temporal import opening

def audit():
    m=get(OUT/"new_game_manifest.json");identity=get(OUT/"identity_audit.json")
    check_files(identity["source_files"]);check_files(identity["files"])
    previous,rooms,exact,sem=prior()
    assert identity["historical_field_hashes"]=={k:tag(sorted(s)) for k,s in previous.items()}
    assert identity["historical_openings"]==sorted(th(s) for s in rooms)
    historical=get(E[10]/"new_game_manifest.json")
    xrooms=set(historical["new_opening_multiplicities"])
    orig={r["game_id"]:r for r in stream(E[10]/"discovery_resets.jsonl.gz")}
    new={(r["split"],r["game_id"]):r for r in stream(OUT/"new_screen_receipts.jsonl.gz")}
    static=set(identity["static_openings"]);allowed=[];seen_new=set();locations=set()
    inventory=lines(OUT/"screened_inventory.jsonl.gz")
    reasons=Counter();family=Counter();rooms_seen=Counter();room_scope=Counter();splits=Counter()
    for r in inventory:
        split,gid,path=r["split"],r["game_id"],r["path"]
        assert gid==th(path) and (split,path) not in locations
        locations.add((split,path));splits[split]+=1
        if r["status"]=="registered_identity":
            assert any(r.get(k) in previous[k] for k in IDENTITY)
            continue
        if r["status"]=="outside_native_eligibility":continue
        assert all(r[k] not in previous[k] for k in IDENTITY)
        if r["reset_origin"]=="E10_screen_only":
            rec=orig[gid]
        else:
            rec=new[split,gid];seen_new.add((split,gid))
        reset=rec["reset"]
        assert tag(reset)==rec["sha256"]==r["reset_sha256"] and reset["game_id"]==gid and not(reset["won"] or reset["done"])
        goal,room=opening(reset);task=room+"\n\n"+goal
        assert r["opening_sha256"]==th(room) and r["official_task"]==task
        tests={"registered_opening":room in rooms,"original_example_opening":th(room) in static,
               "registered_full_visible_text":task in exact,"registered_semantic_room_goal":semantic_key(path,task) in sem}
        assert all((k in r["reasons"])==v for k,v in tests.items())
        if "original_example_task" in r["reasons"]:assert th(room) in static
        reasons.update(r["reasons"]);family[r["task_type"]]+=1;rooms_seen[th(room)]+=1
        scope="X_openings" if th(room) in xrooms else "pre_X_openings" if room in rooms else "other"
        room_scope[scope]+=1
        assert (r["status"]=="eligible")==bool(not r["reasons"])
        if r["status"]=="eligible":allowed.append({k:v for k,v in r.items() if k not in ("status","reasons","reset_origin")})
    assert seen_new==set(new) and dict(splits)==identity["inventory_counts"]
    for split in splits:
        paths=sorted([path for sp,path in locations if sp==split],key=lambda p:tag([42,th(p)]))
        assert tag(paths)==historical["inventory"][split]["order_sha256"] and len(paths)==historical["inventory"][split]["count"]
    selected,quota=eligible_order(allowed,m["quota"])
    assert selected==m["games"] and quota==m["quota"] and m["eligible_count"]==len(allowed)
    fixed=unz(OUT/"new_resets.json.gz");assert set(fixed)=={g["task_id"] for g in selected}
    for g in selected:assert tag(fixed[g["task_id"]])==g["reset_sha256"] and g["opening_sha256"] not in identity["historical_openings"]
    return dict(inventory=len(locations),registered_identities_skipped=sum(r["status"]=="registered_identity" for r in inventory),
                native_ineligible=sum(r["status"]=="outside_native_eligibility" for r in inventory),reset_verified=sum(rooms_seen.values()),
                distinct_screened_openings=len(rooms_seen),screened_opening_scopes=dict(room_scope),unique_openings_beyond_history=len(set(rooms_seen)-set(identity["historical_openings"])),
                registered_opening_count=len(rooms),registered_X_opening_count=len(xrooms),family_reset_counts=dict(family),overlapping_exclusion_reasons=dict(reasons),
                strictly_eligible=len(allowed),selected=len(selected),newly_obtained_receipts=len(new),reused_E10_receipts=sum(r.get("reset_origin")=="E10_screen_only" for r in inventory))

if __name__=="__main__":locked(OUT/"coverage_diagnostics.json",audit())
