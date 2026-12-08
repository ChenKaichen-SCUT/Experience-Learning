"""Pre-register all interventions, checking both native initial requests against archived HTTP bodies."""

from collections import Counter, defaultdict

from common2 import (ARMS, COHORTS, HERE, ONE, OUT, START, ZERO, configure_model, digest,
                     examples, filehash, first_request, fixed, game_task, jsonl, lines, outcome, packed,
                     prior_files, prior_inputs, read, relative, rows_csv, sources)


def example_metadata(model):
    src, contents = sources(), examples()
    docs = read(ZERO / "retrieval_catalog.json")["docs"]
    counts = Counter(r["game_id"] for r in src.values())
    result = {}
    for d in docs:
        for t in d["trajectories"]:
            h, body = t["id"], t["trajectory"]
            s = src.get(h)
            actions = [e["action"] for e in s["trajectory"] if e["action"] is not None] if s else []
            trajectory_tokens = model.tokens(body)
            if s:
                assert s["trajectory_text"] == body and s["trajectory_tokens"] == trajectory_tokens
                assert len(actions) == s["env_steps"] and s["trajectory"][-1]["won"]
            result[h] = dict(example_id=h, task_family=d["env_name"], shortest_id=d["shortest_id"],
                source_game_id=s["game_id"] if s else None, source_game_alias=s["game_alias"] if s else None,
                env_steps=s["env_steps"] if s else None,
                scripted_actions=None if s else sum(line.startswith("> ") and not line.startswith("> think:")
                                                    for line in contents[h].splitlines()),
                trajectory_tokens=trajectory_tokens, rendered_tokens=model.tokens(contents[h]),
                rendered_sha256=digest(contents[h]), source_successes=counts[s["game_id"]] if s else None,
                repeated_action_occurrences=len(actions)-len(set(actions)) if s else None,
                adjacent_repeats=sum(a == b for a,b in zip(actions, actions[1:])) if s else None,
                no_effect_feedback=sum(e["observation"] == "Nothing happens." for e in s["trajectory"]) if s else None)
    return result


def build():
    from execute1 import assemble
    from analyze_experiences import inputs
    import upstream as official
    from verify1 import verify as verify_previous

    verify_previous()
    reference = read(ONE / "release_manifest.json")
    for folder, section in ((ONE, "files"), (ONE.parent, "source_files")):
        for name, expected in reference[section].items():
            assert filehash(folder / name) == expected
    model = configure_model()
    with model.serving():
        assert read(OUT / "model_runtime.json") == read(ONE / "model_runtime.json")
        metadata = example_metadata(model)
    contents, src = examples(), sources()
    rules = read(ONE / "final_rules_p1.json")["rules"]
    assert len(rules) == 17 and len(src) == 27 and len({r["game_id"] for r in src.values()}) == 14
    published = {r["task_id"]: r for r in rows_csv(ONE / "task_comparison.csv")}
    catalog, phase_b, matrix, executions, audit = [], [], [], {}, {}
    filter_path = ONE / "original_filter_p1_episodes.jsonl"
    alt = {r["task_id"]: (i, r) for i,r in enumerate(lines(filter_path), 1)}
    for cohort, split in COHORTS.items():
        games, resets, retrieval = prior_inputs(cohort)
        paths = prior_files(cohort)
        history = {k: lines(path) for k,path in paths.items()}
        mixture, changes = Counter(), Counter()
        for i,(g,q) in enumerate(zip(games, retrieval, strict=True)):
            tid = g["task_id"]
            record = {k: vals[i] for k, vals in history.items()}
            reset = record["E2-P1"]["initial"]
            proof = resets[tid]["reset_sha256"]
            assert game_task(reset) == g["official_task"] == q["query_text"]
            assert tid == q["query_task_id"] and g["game_id"] == q["query_game_id"]
            for k,r in record.items():
                assert (tid, g["game_id"], proof) == (r["task_id"], r["game_id"], digest(r["initial"]))
                assert str(r["success"]) == published[tid][k + "_success"]
                assert r["termination_reason"] == published[tid][k + "_termination_reason"]
            static = [f"static/{g['task_type']}/{j}" for j in range(2)]
            dynamic = q["selected_trajectory_ids"]
            assert [contents[h] for h in static] == list(official.alf.FEWSHOTS[g["task_type"]])
            assert [contents[h] for h in dynamic] == q["selected_trajectory_contents"]
            slots = [j for j,h in enumerate(dynamic) if h in src]
            mixture[len(slots)] += 1
            changes[int(record["E3-P1"]["success"]) - int(record["E2-P1"]["success"])] += 1
            locked_docs = dict(zip(q["candidate_trajectory_ids"], q["candidate_scores"], strict=True))
            assert list(locked_docs.values()) == sorted(locked_docs.values())
            assert set(locked_docs) == {m["shortest_id"] for m in metadata.values() if m["task_family"] == g["task_type"]}
            historical_dists = [d for h,d in locked_docs.items() if h in src]
            def ranks(h):
                representative = metadata[h]["shortest_id"]
                dist = locked_docs[representative]
                return dict(embedding_distance=dist, original_document_rank=list(locked_docs).index(representative)+1,
                            embedding_rank=1+sum(d < dist for d in historical_dists) if h in src else None,
                            equally_distant_history_documents=sum(d == dist for d in historical_dists))
            candidates = [h for h in src if src[h]["task_type"] == g["task_type"]]
            catalog.append(dict(target_task_id=tid, target_game_id=g["game_id"], task_identity=g,
                target_cohort=cohort, split=split, initial_visible=reset["observation"], reset_sha256=proof,
                static=[dict(**metadata[h], **ranks(h)) for h in static],
                dynamic=[dict(**metadata[h], **ranks(h)) for h in dynamic],
                retrieved_documents=[dict(example_id=h, **ranks(h)) for h in locked_docs],
                arms={k:dict(**outcome(r), path=relative(paths[k]), line=i+1,
                             initial_request_sha256=digest(first_request(r))) for k,r in record.items()}))
            archived = defaultdict(list)
            native = [(record[k], paths[k], i+1) for k in ("E2-P1", "E3-P1")]
            if tid in alt:
                n,r = alt[tid]
                native.append((r, filter_path, n))
            for ar,p,n in native:
                assert ar["game_id"] == g["game_id"] and digest(ar["initial"]) == proof and ar["used_rules"]
                archived[digest(first_request(ar))].append((ar,p,n))
            def register(ids):
                rendered = [contents[h] for h in ids]
                msgs = assemble(g, reset, "E3", rules, {"selected_trajectory_contents": rendered})
                req = dict(first_request(record["E2-P1"]), messages=msgs)
                req_sha = digest(req)
                key = tid + "-" + req_sha
                if key not in executions:
                    matches = archived.get(req_sha, [])
                    for ar,p,n in matches:
                        assert first_request(ar) == req and [contents[h] for h in ar["selected_ids"]] == rendered
                    if matches:
                        assert len({ar["success"] for ar,p,n in matches}) == 1
                    executions[key] = dict(target_task_id=tid, target_game_id=g["game_id"], split=split,
                        reset_sha256=proof, request_sha256=req_sha, example_ids=ids.copy(),
                        rendered_example_sha256=[digest(t) for t in rendered],
                        existing=[dict(path=relative(p), line=n, selected_ids=ar["selected_ids"]) for ar,p,n in matches])
                return key
            ss, dd = register(static), register(dynamic)
            assert executions[ss]["request_sha256"] == digest(first_request(record["E2-P1"]))
            assert executions[dd]["request_sha256"] == digest(first_request(record["E3-P1"]))
            b = dict(target_task_id=tid, target_cohort=cohort, static_ids=static, dynamic_ids=dynamic,
                     history_slots=[j+1 for j in slots], SS=ss, dynamic=dd)
            if len(slots)==1:
                j = slots[0]
                matched = dynamic.copy()
                matched[j] = next(h for h in static if h != dynamic[1-j])
                b.update(matched_SS=register(matched), matched_static_ids=matched)
            if len(slots)==2:
                b.update(HS=register([dynamic[0],static[1]]), SH=register([static[0],dynamic[1]]), HH=dd)
            phase_b.append(b)
            for h in candidates:
                for j in (0,1):
                    ids = static.copy()
                    ids[j] = h
                    matrix.append(dict(target_task_id=tid, target_cohort=cohort, source_trajectory_id=h,
                        example_position=j+1, companion_example_id=ids[1-j], **ranks(h),
                        baseline=ss, intervention=register(ids)))
        audit[cohort] = dict(n=len(games), history_counts=[mixture[i] for i in range(3)],
                             gain=changes[1], loss=changes[-1], net=changes[1]-changes[-1])
    assert [(a["history_counts"],a["gain"],a["loss"]) for a in audit.values()] == [([32,87,15],9,31),([25,86,17],15,22)]
    blind = [[k,h,t,digest(req)] for k,h,t,data,req in inputs()]
    manifest = dict(baseline_commit=START, phase_a=audit, example_metadata=metadata,
                    phase_b=phase_b, matrix=matrix, executions=executions, blind_requests=blind)
    fixed(OUT / "intervention_manifest.json", manifest)
    catalog_path = OUT / "experience_target_catalog.jsonl"
    if catalog_path.exists():
        assert lines(catalog_path) == catalog
    else:
        jsonl(catalog_path, catalog)
    fixed(OUT / "freeze.json", dict(baseline_commit=START,
          baseline_manifests={relative(p):filehash(p) for p in (ZERO/"release_manifest.json", ONE/"release_manifest.json")},
          files={f:filehash(OUT/f) for f in ("intervention_manifest.json","experience_target_catalog.jsonl","model_runtime.json")},
          code={f:filehash(HERE/f) for f in ("common2.py","prepare_transfer.py","evaluate_interventions.py","analyze_experiences.py",
                "blind_prompts.json","design.json","resolved_config.yaml","PROTOCOL.zh.md")}))
    print("Phase A", audit, "matrix",len(matrix),"distinct planned executions",len(executions),
          "new",sum(not e["existing"] for e in executions.values()),"unique blind bodies",len({r[-1] for r in blind}), flush=True)
