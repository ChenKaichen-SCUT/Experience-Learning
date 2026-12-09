"""Join the frozen E2 receipts in the trusted data adapter, separate features from labels."""
from collections import Counter, defaultdict

from io3 import HERE, ONE, OUT, START, TWO, ZERO, csvrows, dumpjl, fh, get, jl, put, rel, sha, tag


def prepare(save=True):
    paths=[TWO/n for n in ("transfer_matrix.csv","experience_target_catalog.jsonl","intervention_manifest.json",
            "intervention_episodes.jsonl","predictive_signal_analysis.json","EXPEL_2_REPORT.md")]
    paths += [ZERO/"experience_pool.jsonl", ZERO/"retrieval_catalog.json", ONE/"final_rules_p1.json"]
    src={r["trajectory_id"]:r for r in jl(paths[6]) if r["success"]}
    cat=get(paths[7])
    assert len(src)==27 and len(get(paths[8])["rules"])==17
    contents={r["id"]: d["task"]+"\n"+r["trajectory"] for d in cat["docs"] for r in d["trajectories"]}
    assert all(contents[h].endswith("\n"+s["trajectory_text"]) for h,s in src.items())
    manifest=get(paths[2])
    meta=manifest["example_metadata"]
    assert all(tag(t)==meta[h]["rendered_sha256"] for h,t in contents.items())
    aliases=defaultdict(list)
    for h in sorted(src):
        aliases[contents[h]].append(h)
    canonical={h:ids[0] for ids in aliases.values() for h in ids}
    episodes={e["execution_id"]:e for e in jl(paths[3])}
    assert len(episodes)==len(manifest["executions"])==2099
    decisions={b["target_task_id"]:b for b in manifest["phase_b"]}
    catalog={g["target_task_id"]:g for g in jl(paths[1])}
    rows=csvrows(paths[0])
    conditions=defaultdict(list)
    pairs=set()
    refs={}
    def ref(e):
        return {k:e[k] for k in ("execution_id","episode_sha256","request_sha256","reset_sha256","path","line","origin")}
    for line,(r,m) in enumerate(zip(rows,manifest["matrix"],strict=True),2):
        t,h,pos=r["target_task_id"],r["source_trajectory_id"],int(r["example_position"])
        c=r["companion_example_id"]
        b,e=episodes[r["baseline_id"]],episodes[r["intervention_id"]]
        g=catalog[t]
        assert (m["target_task_id"],m["source_trajectory_id"],m["example_position"],m["companion_example_id"],
                m["baseline"],m["intervention"])==(t,h,pos,c,b["execution_id"],e["execution_id"])
        assert e["target_game_id"]==b["target_game_id"]==r["target_game_id"]==g["target_game_id"]
        assert e["episode_sha256"]==r["episode_sha256"] and r["source_text_sha256"]==tag(contents[h])
        expected=[z["rendered_sha256"] for z in g["static"]]
        assert b["execution_id"]==decisions[t]["SS"] and manifest["executions"][b["execution_id"]]["rendered_example_sha256"]==expected
        expected[pos-1]=tag(contents[h])
        assert tag(contents[c])==expected[2-pos] and manifest["executions"][e["execution_id"]]["rendered_example_sha256"]==expected
        y0,y=int(b["success"]),int(e["success"])
        assert (int(r["baseline_success"]),int(r["intervention_success"]),int(r["transfer_delta"]))==(y0,y,y-y0)
        key=t,canonical[h],pos,c
        assert refs.setdefault(key,(b["execution_id"],e["execution_id"]))==(b["execution_id"],e["execution_id"])
        conditions[key].append((h,line,float(r["embedding_distance"]),int(r["original_document_rank"]),int(r["original_shortest_attempt"])))
        pairs.add((t,h))
    assert len(catalog)==262 and len(pairs)==1167 and len(rows)==2334
    assert len({v[1] for v in refs.values()})==len(refs)
    visible={}
    by_task=defaultdict(dict)
    feedback=[]
    for i,((t,h,pos,c),members) in enumerate(sorted(conditions.items()),1):
        g=catalog[t]
        b,e=(episodes[z] for z in refs[t,h,pos,c])
        official=g["task_identity"]["official_task"]
        assert g["initial_visible"].endswith(official)
        f=dict(feedback_id=f"F{i:04d}",target=t,game_id=g["target_game_id"],cohort=g["target_cohort"],
            visible_sha256=sha(official.encode()),target_description=official,initial_observation=g["initial_visible"],
            content_id=h,source_aliases=sorted(m[0] for m in members),source_game_ids=sorted({src[m[0]]["game_id"] for m in members}),
            matrix_csv_lines=sorted(m[1] for m in members),experience=contents[h],experience_sha256=tag(contents[h]),slot=pos,
            companion_id=c,companion=contents[c],companion_sha256=tag(contents[c]),baseline=ref(b),intervention=ref(e),
            baseline_success=int(b["success"]),intervention_success=int(e["success"]),delta=int(e["success"])-int(b["success"]),
            outcome_pair=("both_win" if b["success"] else "both_fail") if b["success"]==e["success"] else ("gain" if e["success"] else "loss"))
        assert f["source_aliases"]==aliases[contents[h]]
        feedback.append(f)
        # Native G1 tie order is the original document's rank and shortest attempt.
        d,rank,non_short=min((v[2],v[3],1-v[4]) for v in members)
        item=dict(content=h,distance=d,document_rank=rank,non_shortest=non_short)
        assert by_task[t].setdefault(h,item)==item
    for t,g in catalog.items():
        static=[z["example_id"] for z in g["static"]]
        v=g["task_identity"]["official_task"]
        visible[t]=dict(game_id=g["target_game_id"],cohort=g["target_cohort"],visible_sha256=sha(v.encode()),
                description=v,initial=g["initial_visible"],static=static,static_hashes=[tag(contents[z]) for z in static],
                candidates=sorted(by_task[t].values(),key=lambda x:x["content"]))
    assert sum(bool(q["candidates"]) for q in visible.values())==224
    baseids={x["SS"] for x in decisions.values()}
    intids={f["intervention"]["execution_id"] for f in feedback}
    assert len(baseids)==262 and baseids.isdisjoint(intids)
    summary=dict(baseline=START,input_sha256={rel(p):fh(p) for p in paths},total_games=len(visible),cohorts=dict(Counter(q["cohort"] for q in visible.values())),
        original_sources=len(src),rendered_history_contents=len(aliases),logical_source_target_pairs=len(pairs),logical_position_rows=len(rows),
        normalized_feedback=len(feedback),distinct_intervention_executions=len(intids),distinct_controls_all_games=len(baseids),
        distinct_matrix_and_all_controls=len(baseids|intids),distinct_e2_executions_including_other_conditions=len(episodes),
        eligible_by_cohort=dict(Counter(q["cohort"] for q in visible.values() if q["candidates"])),outcome_pairs=dict(Counter(f["outcome_pair"] for f in feedback)),
        content_aliases={v[0]:v for v in aliases.values()},predictor_inputs_exclude_original_arms_and_blind_annotations=True)
    if save:
        dumpjl(OUT/"experience_feedback.jsonl",feedback)
        put(OUT/"visible_tasks.json",visible)
        put(OUT/"feedback_dataset_summary.json",summary)
    return visible,feedback,summary


if __name__=="__main__":
    prepare()
