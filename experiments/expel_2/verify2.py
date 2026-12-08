"""Offline receipt verification for a clean checkout. Requires only Python's standard library."""

import json
import math
from collections import Counter, defaultdict

from common2 import (
    ARMS,
    COHORTS,
    HERE,
    ONE,
    OUT,
    ROOT,
    START,
    digest,
    examples,
    filehash,
    first_request,
    lines,
    outcome,
    prior_files,
    prior_inputs,
    read,
    read_gzip,
    relative,
    rows_csv,
    save,
    sources,
)


def seal():
    outputs = {
        p.relative_to(OUT).as_posix(): filehash(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p.name != "release_manifest.json"
    }
    code = {p.name: filehash(p) for p in sorted(HERE.iterdir()) if p.is_file()}
    save(
        OUT / "release_manifest.json",
        dict(
            baseline_commit=START, algorithm="sha256", files=outputs, source_files=code
        ),
    )


def verify_blind(plan, games):
    from analyze_experiences import parse, visible

    prompts = read(HERE / "blind_prompts.json")
    model = read(OUT / "model_runtime.json")["model"]
    src = sources()
    seen, logical = {}, []
    rows_spec = [
        ("source", "source_experience_analysis.jsonl"),
        ("compatibility", "target_compatibility_analysis.jsonl"),
    ]
    for kind, f in rows_spec:
        for r in lines(OUT / f):
            tid, hid = r["target_task_id"], r["source_trajectory_id"]
            if kind == "source":
                assert tid is None
                target = None
            else:
                g = games[tid]
                assert src[hid]["task_type"] == g["task_identity"]["task_type"]
                target = dict(
                    official_task=g["task_identity"]["official_task"],
                    initial_observation=g["initial_visible"],
                )
            data = visible(kind, src[hid], target)
            messages = [
                dict(role="system", content=prompts[kind]),
                dict(role="user", content=json.dumps(data, ensure_ascii=False)),
            ]
            req = dict(
                model=model,
                messages=messages,
                stream=False,
                temperature=0,
                top_k=1,
                top_p=1,
                min_p=0,
                repeat_penalty=1,
                seed=42,
                cache_prompt=False,
                max_tokens=-1,
                chat_template_kwargs={"enable_thinking": False},
            )
            key = digest(req)
            assert r["request"] == req and r["request_sha256"] == key
            raw = (r["response"] or {}).get("choices") or [{}]
            assert (raw[0].get("message", {}).get("content") or "") == r["raw_output"]
            assert raw[0].get("finish_reason") == r["finish_reason"]
            annotation = parse(kind, data, r["raw_output"], r["finish_reason"])
            assert all(v == r[k] for k, v in annotation.items())
            receipt = digest(
                {
                    k: v
                    for k, v in r.items()
                    if k not in ("target_task_id", "source_trajectory_id")
                }
            )
            assert seen.setdefault(key, receipt) == receipt
            logical.append([kind, hid, tid, key])
    assert logical == plan["blind_requests"] and len(logical) == 1194
    assert len(seen) == read(OUT / "blind_complete.json")["unique_requests"]
    assert {(h, t) for k, h, t, _ in logical if k == "compatibility"} == {
        (h, t)
        for h, s in src.items()
        for t, g in games.items()
        if s["task_type"] == g["task_identity"]["task_type"]
    }
    return len(seen)


def validate_episode(row, baseline, expected, spec, ex):
    assert (
        row["initial"] == baseline["initial"]
        and row["game_id"] == spec["target_game_id"]
    )
    assert outcome(row)["success"] == row["success"] and row["used_rules"]
    assert (
        row["task_id"] == baseline["task_id"]
        and digest(row["initial"]) == spec["reset_sha256"]
    )
    assert first_request(row) == expected and digest(expected) == spec["request_sha256"]
    assert [digest(ex[i]) for i in row["selected_ids"]] == spec[
        "rendered_example_sha256"
    ]
    steps = row["trajectory"]
    assert len(steps) == row["env_steps"] <= 20
    calls = row["model_calls"]
    assert len(calls) == row["calls"]
    pending = row.get("refused_requests", [])
    assert len(calls) + len(pending) == row.get("attempted_model_requests", len(calls))
    assert (
        sum(c["response"]["usage"]["prompt_tokens"] for c in calls)
        == row["input_tokens"]
    )
    assert (
        sum(c["response"]["usage"]["completion_tokens"] for c in calls)
        == row["output_tokens"]
    )
    for j, c in enumerate(calls + [dict(request=r["request"]) for r in pending]):
        body = c["request"]
        assert body == dict(expected, messages=body["messages"], cache_prompt=j > 0)
    assigned = []
    for j, step in enumerate(steps, 1):
        assert step["step"] == j and isinstance(step["dispatched"], str)
        assert isinstance(step["environment"]["observation"], str)
        assert isinstance(step["environment"]["won"], bool)
        indices = step["model_call_indices"]
        assert indices and all(calls[i - 1]["step"] == j for i in indices)
        assigned.extend(indices)
    assert sorted(assigned + row.get("unexecuted_call_indices", [])) == list(
        range(1, len(calls) + 1)
    )
    if row["success"]:
        assert (
            steps[-1]["environment"]["done"]
            and row["termination_reason"] == "environment_won"
        )
    if row["termination_reason"] == "native_context_exhausted":
        receipt = row["native_capacity_receipt"]
        assert (
            receipt["input_tokens"] >= 40960
            or receipt["response"]["usage"]["total_tokens"] >= 40959
        )


def verify_episodes(plan, index, catalog):
    ex = examples()
    grouped = defaultdict(list)
    for key, e in plan["executions"].items():
        grouped[e["target_task_id"]].append((key, e))
    calls = 0
    for cohort in COHORTS:
        games, resets, queries = prior_inputs(cohort)
        prior = {k: lines(p) for k, p in prior_files(cohort).items()}
        alt = lines(ONE / "original_filter_p1_episodes.jsonl") if cohort == "U" else []
        by_path = {relative(p): prior[k] for k, p in prior_files(cohort).items()}
        by_path[relative(ONE / "original_filter_p1_episodes.jsonl")] = alt
        for i, (g, q) in enumerate(zip(games, queries, strict=True)):
            tid = g["task_id"]
            cat = catalog[tid]
            base = prior["E2-P1"][i]
            assert (
                cat["task_identity"] == g
                and cat["initial_visible"] == resets[tid]["observation"]
            )
            assert cat["reset_sha256"] == resets[tid]["reset_sha256"]
            for arm in ARMS:
                row = prior[arm][i]
                metrics = outcome(row)
                assert row["task_id"] == tid and all(
                    cat["arms"][arm][k] == v for k, v in metrics.items()
                )
                assert cat["arms"][arm]["initial_request_sha256"] == digest(
                    first_request(row)
                )
            assert [s["example_id"] for s in cat["dynamic"]] == q[
                "selected_trajectory_ids"
            ]
            assert [
                (d["example_id"], d["embedding_distance"])
                for d in cat["retrieved_documents"]
            ] == list(
                zip(q["candidate_trajectory_ids"], q["candidate_scores"], strict=True)
            )
            statics = [ex[v["example_id"]] for v in cat["static"]]
            needle = "\n\n".join(statics)
            first = first_request(base)
            original = first["messages"]
            assert len(original) == 1 and original[0]["content"].count(needle) == 1
            seen_shard = set()
            shard_path = OUT / "episodes" / (tid + ".jsonl.gz")
            shard = read_gzip(shard_path) if shard_path.is_file() else []
            for key, spec in grouped[tid]:
                rec = index[key]
                replace = "\n\n".join(ex[h] for h in spec["example_ids"])
                expected = dict(
                    first,
                    messages=[
                        dict(
                            original[0],
                            content=original[0]["content"].replace(needle, replace, 1),
                        )
                    ],
                )
                assert rec["execution_id"] == tid + "-" + digest(expected)
                if rec["origin"] == "published":
                    matches = spec["existing"]
                    assert matches
                    assert (rec["path"], rec["line"]) == (
                        matches[0]["path"],
                        matches[0]["line"],
                    )
                    for ref in matches:
                        old = by_path[ref["path"]][ref["line"] - 1]
                        assert (
                            old["game_id"] == g["game_id"]
                            and old["initial"] == base["initial"]
                            and first_request(old) == expected
                        )
                        assert old["success"] == rec["success"] and [
                            ex[h] for h in old["selected_ids"]
                        ] == [ex[h] for h in spec["example_ids"]]
                    row = by_path[rec["path"]][rec["line"] - 1]
                else:
                    assert (
                        rec["origin"] == "new"
                        and not spec["existing"]
                        and rec["path"]
                        == "experiments/expel_2/outputs/episodes/" + shard_path.name
                    )
                    v = shard[rec["line"] - 1]
                    assert v["execution_id"] == key and key not in seen_shard
                    seen_shard.add(key)
                    row = v["episode"]
                    assert row["freeze_id"] == filehash(OUT / "freeze.json")
                validate_episode(row, base, expected, spec, ex)
                assert (
                    digest(row) == rec["episode_sha256"]
                    and rec["selected_ids"] == row["selected_ids"]
                )
                assert all(rec[k] == v for k, v in outcome(row).items())
                calls += row["calls"] + len(row.get("refused_requests", []))
            assert len(seen_shard) == len(shard)
    return calls


def verify_pairs(rows, paired):
    for c in COHORTS:
        for name, p in paired[c].items():
            group = [
                r for r in rows if r["target_cohort"] == c and r["contrast"] == name
            ]
            gain = [r["target_task_id"] for r in group if int(r["transfer_delta"]) == 1]
            loss = [
                r["target_task_id"] for r in group if int(r["transfer_delta"]) == -1
            ]
            assert len(group) == len({r["target_task_id"] for r in group}) == p["n"]
            assert p["task_ids"]["gain"] == gain and p["task_ids"]["loss"] == loss
            n = len(gain) + len(loss)
            exact = min(
                1.0,
                2
                * sum(math.comb(n, k) for k in range(min(len(gain), len(loss)) + 1))
                / 2**n,
            )
            assert exact == p["exact_mcnemar_two_sided"] and math.isclose(
                p["pp"], 100 * (len(gain) - len(loss)) / len(group), abs_tol=1e-12
            )


def verify_matching(plan, catalog):
    counts = Counter()
    metadata = plan["example_metadata"]
    for case in plan["phase_b"]:
        tid = case["target_task_id"]
        cat = catalog[tid]
        static = [r["example_id"] for r in cat["static"]]
        dynamic = [r["example_id"] for r in cat["dynamic"]]
        slots = [j for j, h in enumerate(dynamic) if metadata[h]["source_game_id"]]
        assert [j + 1 for j in slots] == case["history_slots"]
        expected = {"SS": static, "dynamic": dynamic}
        if len(slots) == 1:
            j = slots[0]
            matched = dynamic.copy()
            matched[j] = next(s for s in static if s != dynamic[1 - j])
            assert matched == case["matched_static_ids"]
            expected["matched_SS"] = matched
        elif len(slots) == 2:
            expected.update(
                HS=[dynamic[0], static[1]], SH=[static[0], dynamic[1]], HH=dynamic
            )
        else:
            assert set(dynamic) == set(static)
        for key, ids in expected.items():
            spec = plan["executions"][case[key]]
            assert spec["target_task_id"] == tid and spec[
                "rendered_example_sha256"
            ] == [metadata[h]["rendered_sha256"] for h in ids]
        counts[tid[0], len(slots)] += 1
    assert [[counts[c, i] for i in range(3)] for c in COHORTS] == [
        [32, 87, 15],
        [25, 86, 17],
    ]


def verify_signals(matrix, signals):
    from statistics import correlation, mean

    def ranks(values):
        return [
            sum(y < x for y in values) + (1 + sum(y == x for y in values)) / 2
            for x in values
        ]

    source = {
        r["source_trajectory_id"]: r
        for r in lines(OUT / "source_experience_analysis.jsonl")
    }
    compat = {
        (r["target_task_id"], r["source_trajectory_id"]): r
        for r in lines(OUT / "target_compatibility_analysis.jsonl")
    }
    groups = defaultdict(list)
    for r in matrix:
        s, t = (
            source[r["source_trajectory_id"]],
            compat[r["target_task_id"], r["source_trajectory_id"]],
        )
        assert (r["process_coverage"], r["compatibility"]) == (s["label"], t["label"])
        counts = (
            Counter(c["status"] for c in t["parsed"]["conditions"])
            if t["parse_status"] == "valid"
            else None
        )
        for k in ("supported", "contradicted", "unknown"):
            assert r["conditions_" + k] == (
                str(counts[k]) if counts is not None else ""
            )
        groups[r["target_task_id"], r["example_position"]].append(r)
    for c in COHORTS:
        for key, get in (
            ("similarity", lambda r: -float(r["embedding_distance"])),
            ("length_tokens", lambda r: int(r["trajectory_tokens"])),
            (
                "coverage",
                lambda r: {"complete": 1, "partial": 0}.get(r["process_coverage"]),
            ),
            (
                "compatibility",
                lambda r: {"helpful": 1, "misleading": 0}.get(r["compatibility"]),
            ),
        ):
            result = defaultdict(list)
            for (tid, j), group in groups.items():
                if tid[0] != c:
                    continue
                observations = [
                    (get(r), int(r["transfer_delta"]))
                    for r in group
                    if get(r) is not None
                ]
                if observations:
                    x, y = zip(*observations)
                    if len(set(x)) > 1 and len(set(y)) > 1:
                        result[tid].append(correlation(ranks(x), ranks(y)))
            reported = signals["cohorts"][c]["within_target"][key]["spearman"]
            assert reported["targets"] == len(result)
            if result:
                assert math.isclose(
                    reported["mean"],
                    mean(mean(v) for v in result.values()),
                    abs_tol=1e-12,
                )
            else:
                assert reported["mean"] is None


def verify():
    from contrasts2 import binary_label, comparisons
    from verify1 import verify as previous

    previous()
    rel = read(OUT / "release_manifest.json")
    lock = read(OUT / "freeze.json")
    assert rel["baseline_commit"] == lock["baseline_commit"] == START
    for manifest, section, folder in (
        (lock, "files", OUT),
        (lock, "code", HERE),
        (rel, "files", OUT),
        (rel, "source_files", HERE),
        (lock, "baseline_manifests", ROOT),
        (read(OUT / "blind_complete.json"), "files", OUT),
    ):
        for name, h in manifest[section].items():
            assert filehash(folder / name) == h, name
    plan = read(OUT / "intervention_manifest.json")
    catalog = {
        r["target_task_id"]: r for r in lines(OUT / "experience_target_catalog.jsonl")
    }
    index = {r["execution_id"]: r for r in lines(OUT / "intervention_episodes.jsonl")}
    assert len(catalog) == 262 and set(index) == set(plan["executions"])
    blind_verified = verify_blind(plan, catalog)
    verify_matching(plan, catalog)
    requests = verify_episodes(plan, index, catalog)
    src = sources()
    planned = plan["matrix"]
    matrix = rows_csv(OUT / "transfer_matrix.csv")
    assert len(matrix) == len(planned) == 2334
    assert {
        (r["target_task_id"], r["source_trajectory_id"], int(r["example_position"]))
        for r in matrix
    } == {
        (t, h, j)
        for t, g in catalog.items()
        for h, s in src.items()
        if g["task_identity"]["task_type"] == s["task_type"]
        for j in (1, 2)
    }
    sums = defaultdict(Counter)
    for r, p in zip(matrix, planned, strict=True):
        tid, h, j = (
            r["target_task_id"],
            r["source_trajectory_id"],
            int(r["example_position"]),
        )
        assert (tid, h, j) == (
            p["target_task_id"],
            p["source_trajectory_id"],
            p["example_position"],
        )
        static = [s["example_id"] for s in catalog[tid]["static"]]
        ids = static.copy()
        ids[j - 1] = h
        ex = plan["example_metadata"]
        assert plan["executions"][p["intervention"]]["rendered_example_sha256"] == [
            ex[x]["rendered_sha256"] for x in ids
        ]
        assert p["companion_example_id"] == r["companion_example_id"] == ids[2 - j]
        a, b = index[r["intervention_id"]], index[r["baseline_id"]]
        vals = [x["success"] for x in (a, b)]
        assert vals == [int(r["intervention_success"]), int(r["baseline_success"])]
        assert int(r["transfer_delta"]) == int(vals[0]) - int(vals[1]) and r[
            "outcome_pair"
        ] == binary_label(*vals)
        assert (
            r["intervention_id"] == p["intervention"]
            and r["baseline_id"] == p["baseline"]
        )
        assert r["episode_sha256"] == a["episode_sha256"]
        assert (
            r["source_game_id"],
            int(r["trajectory_tokens"]),
            int(r["source_env_steps"]),
        ) == (src[h]["game_id"], src[h]["trajectory_tokens"], src[h]["env_steps"])
        distances = {
            d["example_id"]: d["embedding_distance"]
            for d in catalog[tid]["retrieved_documents"]
        }
        distance = distances[ex[h]["shortest_id"]]
        assert distance == float(r["embedding_distance"]) and int(
            r["embedding_rank"]
        ) == 1 + sum(d < distance for sid, d in distances.items() if sid in src)
        sums[(r["target_cohort"], h)][r["outcome_pair"]] += 1
    wide = rows_csv(OUT / "transfer_matrix_by_source.csv")
    assert [(r["source_trajectory_id"], int(r["example_position"])) for r in wide] == [
        (h, j) for h in sorted(src) for j in (1, 2)
    ]
    observed = {
        (r["source_trajectory_id"], int(r["example_position"]), r["target_task_id"]): r[
            "outcome_pair"
        ]
        for r in matrix
    }
    for r in wide:
        assert list(r) == ["source_trajectory_id", "example_position", *catalog]
        for tid in catalog:
            assert r[tid] == observed.get(
                (r["source_trajectory_id"], int(r["example_position"]), tid), ""
            )
    for s in rows_csv(OUT / "transfer_by_source.csv"):
        if s["scope"] == "matrix" and s["level"] == "trajectory_cohort":
            counts = sums[s["target_cohort"], s["source_trajectory_id"]]
            assert [
                int(s[k]) for k in ("positive", "negative", "both_win", "both_fail")
            ] == [counts[k] for k in ("gain", "loss", "both_win", "both_fail")]
    b, interaction = comparisons(plan, index)

    def flat(r):
        return {k: "" if v is None else str(v) for k, v in r.items()}

    assert list(map(flat, b)) == rows_csv(OUT / "intervention_comparison.csv")
    assert list(map(flat, interaction)) == rows_csv(
        OUT / "two_history_interactions.csv"
    )
    signals = read(OUT / "predictive_signal_analysis.json")
    verify_signals(matrix, signals)
    verify_pairs(b, signals["direct_paired"])
    for c, expected in (("U", (9, 31)), ("V", (15, 22))):
        decomp = signals["additive_decomposition"][c]
        for k, d in decomp.items():
            recorded = (
                sum(r["interaction"] for r in interaction if r["target_cohort"] == c)
                if k == "interaction"
                else sum(
                    r["transfer_delta"]
                    for r in b
                    if r["target_cohort"] == c and r["contrast"] == k
                )
            )
            assert d == recorded
        assert sum(decomp.values()) == 2 * decomp["retrieval_vs_native"]
        paired = signals["direct_paired"][c]["retrieval_vs_native"]
        assert (paired["counts"]["gain"], paired["counts"]["loss"]) == expected
        assert (
            len(signals["b13"]["cohorts"][c]["actual"]["removal_restores"])
            == signals["b13"]["paired"][c]["actual_B13_added"]["counts"]["loss"]
        )
    print(
        f"Verified 262 target identities, 205 original history targets, {len(matrix)} logical position cells, "
        f"{len(index)} distinct actor episodes, {requests} actor HTTP requests and {blind_verified} distinct blind requests.",
        flush=True,
    )
