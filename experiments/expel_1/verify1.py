"""Check the P1 release using only the standard library and the committed P0 bundle."""

import csv
import math
from study import (
    BASE_OUT,
    HERE,
    OUT,
    PRIMARY_CONTRASTS,
    filehash,
    lines,
    packed,
    read,
    save,
    sha,
)


def seal():
    target = OUT / "release_manifest.json"
    files = {
        p.relative_to(OUT).as_posix(): filehash(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p != target
    }
    sources = {
        p.name: filehash(p)
        for p in sorted(HERE.iterdir())
        if p.is_file() and p.suffix in (".py", ".json", ".yaml", ".md")
    }
    save(
        target,
        dict(
            algorithm="sha256",
            files=files,
            source_files=sources,
            baseline_release_sha256=filehash(BASE_OUT / "release_manifest.json"),
        ),
    )


def verify_learning():
    audit = lines(OUT / "parser_replay.jsonl")
    p0 = lines(BASE_OUT / "learning_trace.jsonl")
    p1 = lines(OUT / "learning_trace_p1.jsonl")
    lm = read(OUT / "learning_metrics.json")
    comps = lm["prompt_components"]
    pool = {r["trajectory_id"]: r for r in lines(BASE_OUT / "experience_pool.jsonl")}
    prev = []
    for a, b, c in zip(audit, p0, p1, strict=True):
        assert (
            a["call_id"] == b["call_id"] == c["call_id"]
            and a["trajectory_ids"] == b["trajectory_ids"] == c["trajectory_ids"]
        )
        assert all(
            a[k] == b[k]
            for k in (
                "raw_model_output",
                "rules_before",
                "rules_after",
                "parsed_operations",
                "rejected_operations",
                "changes",
                "update_exception",
            )
        )
        assert (
            c["request"]["messages"] == c["messages"]
            and c["raw_model_output"]
            == c["response"]["choices"][0]["message"]["content"]
        )
        assert c["rules_before"] == prev and c["usage"] == c["response"]["usage"]
        assert {k: v for k, v in b["request"].items() if k != "messages"} == {
            k: v for k, v in c["request"].items() if k != "messages"
        }
        original = b["messages"][0]["content"]
        actual = c["messages"][0]["content"]

        def displayed(rows):
            return (
                "\n".join(f"{i}. {txt}" for i, (txt, n) in enumerate(rows, 1))
                if rows
                else "1. "
            )

        def oldlist(rows):
            return (
                "Here are the EXISTING RULES:\n" + displayed(rows) + "\n\nBy examining"
            )

        assert original.count(oldlist(b["rules_before"])) == 1
        rebuilt = original.replace(oldlist(b["rules_before"]), oldlist(prev))
        old_suffix = comps["upstream_suffix"][
            "full" if len(b["rules_before"]) >= 10 else "not_full"
        ]
        new_suffix = comps["upstream_suffix"]["full" if len(prev) >= 10 else "not_full"]
        assert rebuilt.endswith(old_suffix)
        rebuilt = rebuilt[: -len(old_suffix)] + new_suffix
        assert (
            sha(packed([dict(role="user", content=rebuilt)]))
            == c["p0_wording_same_state_sha256"]
        )
        assert (
            rebuilt.count(comps["p0"]) == 1
            and rebuilt.replace(comps["p0"], comps["p1"]) == actual
        )
        assert all(pool[t]["trajectory_text"] in actual for t in c["trajectory_ids"])
        prev = c["rules_after"]
    assert len(p1) == 20 and prev == read(OUT / "final_rules_p1.json")["rules"]
    assert sha(packed(p1)) == read(OUT / "final_rules_p1.json")["trace_sha256"]
    metrics = read(OUT / "learning_metrics.json")
    for name, events in (("P0", p0), ("P1", p1)):
        last_writer = {}
        for event in events:
            for change in event["changes"]:
                before, after = change["before"], change["after"]
                if after is not None and (before is None or before[0] != after[0]):
                    last_writer[after[0]] = event
        final = metrics[name]["final"]
        sources = []
        for (text, score), rule in zip(
            events[-1]["rules_after"], final["history"]["final"], strict=True
        ):
            assert [rule["text"], rule["votes"]] == [text, score]
            source = last_writer[text]
            assert rule["retained_wording_source"] == {
                k: source.get(k)
                for k in ("call_id", "stage", "game_alias", "trajectory_ids")
            }
            if source["stage"] == "compare":
                sources.append(source)
        assert final["retained_wordings_from_comparisons"] == len(sources)
        assert final["mixed_games_with_retained_wording"] == sorted(
            {s["game_alias"] for s in sources}
        )
        for label in ("all", "compare", "success"):
            rows = [e for e in events if label == "all" or e["stage"] == label]
            m = metrics[name][label]
            assert m["calls"] == len(rows)
            assert m["zero_parsed_calls"] == [
                e["call_id"] for e in rows if not e["parsed_operations"]
            ]
            assert m["changed_calls"] == [
                e["call_id"] for e in rows if e["rules_before"] != e["rules_after"]
            ]
            assert m["parsed_operations"] == sum(
                len(e["parsed_operations"]) for e in rows
            )
            assert m["actual_operations"] == sum(
                c["after"] is not None for e in rows for c in e["changes"]
            )
            assert m["updater_rejections"] == sum(
                c["stage"] == "updater" for e in rows for c in e["rejected_operations"]
            )
            assert m["input_tokens"] == sum(
                e["response"]["usage"]["prompt_tokens"] for e in rows
            )
            assert m["output_tokens"] == sum(
                e["response"]["usage"]["completion_tokens"] for e in rows
            )
    return {
        k: "\n".join(f"{i}. {t}" for i, (t, n) in enumerate(r, 1))
        for k, r in (("P0", p0[-1]["rules_after"]), ("P1", prev))
    }


def verify_shadow():
    original = {r["call_id"]: r for r in lines(BASE_OUT / "learning_trace.jsonl")}
    components = read(OUT / "learning_metrics.json")["prompt_components"]
    shadow = lines(OUT / "fixed_prefix_diagnostic.jsonl")
    assert [r["call_id"] for r in shadow] == ["L002", "L018"]
    for event in shadow:
        old = original[event["call_id"]]
        assert (
            event["rule_state"] == old["rules_before"]
            and event["trajectory_ids"] == old["trajectory_ids"]
        )
        message = old["request"]["messages"][0]
        content = message["content"].replace(components["p0"], components["p1"])
        expected = dict(old["request"], messages=[dict(message, content=content)])
        assert expected == event["request"] and content != message["content"]
        assert (
            event["response"]["choices"][0]["message"]["content"]
            == event["raw_model_output"]
        )
        assert event["request_sha256"] == sha(packed(expected))


def verify():
    manifest = read(OUT / "release_manifest.json")
    for root, entries in ((OUT, manifest["files"]), (HERE, manifest["source_files"])):
        for name, digest in entries.items():
            assert filehash(root / name) == digest, name
    freeze = read(OUT / "execution_freeze.json")
    for root, entries in ((HERE, freeze["code"]), (OUT, freeze["files"])):
        for name, digest in entries.items():
            assert filehash(root / name) == digest, name
    assert (
        manifest["baseline_release_sha256"]
        == freeze["baseline_manifest_sha256"]
        == filehash(BASE_OUT / "release_manifest.json")
    )
    from verify import verify as verify_old

    verify_old()
    from cohort_audit import verify_cohort

    verify_cohort()
    cards = verify_learning()
    verify_shadow()
    catalog = read(BASE_OUT / "retrieval_catalog.json")["docs"]
    examples = {d["shortest_id"]: d["task"] + "\n" + d["shortest"] for d in catalog}
    opts = lines(BASE_OUT / "eval_full_expel.jsonl")[0]["model_calls"][0]["request"]
    fixed = {k: v for k, v in opts.items() if k not in ("messages", "cache_prompt")}
    metric = read(OUT / "metrics_summary.json")
    nnew = ncalls = 0
    comparisons = {}
    with (OUT / "task_comparison.csv").open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            comparisons[(row["cohort"], row["task_id"])] = row
    for co in ("diagnostic", "independent"):
        gpath = (
            BASE_OUT / "test_manifest.json"
            if co == "diagnostic"
            else OUT / "independent_manifest.json"
        )
        qpath = (
            BASE_OUT / "retrieval_trace.jsonl"
            if co == "diagnostic"
            else OUT / "independent_retrieval.jsonl"
        )
        resets = read(
            BASE_OUT / "test_resets.json"
            if co == "diagnostic"
            else OUT / "independent_resets.json"
        )
        games = read(gpath)["games"]
        queries = {r["query_task_id"]: r for r in lines(qpath)}
        ids = [g["task_id"] for g in games]
        first_requests = {}
        if co == "diagnostic":
            files = {
                "E2-P1": OUT / "eval_insights_p1.jsonl",
                "E3-P1": OUT / "eval_full_p1.jsonl",
            }
            oldfiles = {
                "E0": "no_learning",
                "E1": "retrieve_only",
                "E2-P0": "insights_only",
                "E3-P0": "full_expel",
            }
            wins = {}
            for arm, filename in oldfiles.items():
                reference = lines(BASE_OUT / f"eval_{filename}.jsonl")
                wins[arm] = [r["success"] for r in reference]
                if arm.endswith("-P0"):
                    first_requests[arm] = [first_request(r) for r in reference]
        else:
            files = {
                a: OUT / "independent" / (a + ".jsonl")
                for a in ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
            }
            wins = {}
            known = read(BASE_OUT / "test_manifest.json")
            historical = known["games"] + known["prior_identities"]
            for key in (
                "path",
                "game_id",
                "game_sha256",
                "metadata_sha256",
                "initial_sha256",
                "initial_goal_fingerprint",
            ):
                values = {r[key] for r in games}
                assert len(values) == len(games) and values.isdisjoint(
                    r[key] for r in historical
                )
            oldtexts = {
                r["visible_sha256"] for r in read(gpath)["historical_exposure_ids"]
            }
            assert oldtexts.isdisjoint(r["visible_sha256"] for r in games)
        for name, path in files.items():
            rows = lines(path)
            assert [r["task_id"] for r in rows] == ids
            wins[name] = []
            first_requests[name] = [first_request(r) for r in rows]
            for g, r in zip(games, rows, strict=True):
                assert (
                    r["condition"] == name
                    and r["cohort"] == co
                    and r["game_id"] == g["game_id"]
                )
                assert r["freeze_id"] == sha(
                    packed([sha(packed(freeze)), co, name, "main"])
                )
                assert sha(packed(r["initial"])) == resets[g["task_id"]]["reset_sha256"]
                assert (
                    r["calls"] == len(r["model_calls"])
                    and r["env_steps"] == len(r["trajectory"]) <= 20
                )
                assert (
                    r["success"]
                    == (
                        r["trajectory"][-1]["environment"]
                        if r["trajectory"]
                        else r["initial"]
                    )["won"]
                )
                assert [
                    j for st in r["trajectory"] for j in st["model_call_indices"]
                ] + r.get("unexecuted_call_indices", []) == list(
                    range(1, r["calls"] + 1)
                )
                expected = (
                    queries[g["task_id"]]["selected_trajectory_ids"]
                    if name.startswith("E3")
                    else [f"static/{g['task_type']}/{i}" for i in range(2)]
                )
                assert r["selected_ids"] == expected
                totals = [0, 0]
                for i, c in enumerate(r["model_calls"]):
                    request = c["request"]
                    msg = request["messages"][0]["content"]
                    assert (
                        request["cache_prompt"] == bool(i)
                        and {
                            k: v
                            for k, v in request.items()
                            if k not in ("messages", "cache_prompt")
                        }
                        == fixed
                    )
                    if name == "E0":
                        assert not r["used_rules"] and all(
                            t not in msg for t in cards.values() if t
                        )
                    else:
                        assert r["used_rules"] and cards[name[-2:]] in msg
                    assert g["official_task"] in msg and all(
                        examples[t] in msg for t in expected
                    )
                    reply = c["response"]
                    usage = reply["usage"]
                    totals[0] += usage["prompt_tokens"]
                    totals[1] += usage["completion_tokens"]
                    if reply["choices"][0]["finish_reason"] != "stop":
                        assert (
                            i + 1 == r["calls"]
                            and r["termination_reason"] == "native_context_exhausted"
                            and reply["choices"][0]["finish_reason"] == "length"
                            and usage["total_tokens"] >= 40959
                        )
                        assert reply == r["native_capacity_receipt"]["response"]
                        assert (
                            sha(packed(request))
                            == r["native_capacity_receipt"]["request_sha256"]
                        )
                for refused in r.get("refused_requests", []):
                    cap = r["native_capacity_receipt"]
                    assert (
                        not r["success"]
                        and r["termination_reason"] == "native_context_exhausted"
                    )
                    assert (
                        cap == refused["receipt"]
                        and cap["input_tokens"] >= 40960
                        and cap["response"] is None
                    )
                    assert sha(packed(refused["request"])) == cap["request_sha256"]
                assert totals == [r["input_tokens"], r["output_tokens"]]
                wins[name].append(r["success"])
                nnew += 1
                ncalls += r["calls"]
        for arm in ("E2", "E3"):
            for before, after in zip(
                first_requests[arm + "-P0"], first_requests[arm + "-P1"], strict=True
            ):
                message = before["messages"][0]
                assert message["content"].count(cards["P0"]) == 1
                new_message = dict(
                    message,
                    content=message["content"].replace(cards["P0"], cards["P1"]),
                )
                assert dict(before, messages=[new_message]) == after
        for name, ws in wins.items():
            assert sum(ws) == metric["cohorts"][co]["groups"][name]["successes"]
            assert ws == [
                comparisons[(co, t)][name + "_success"] == "True" for t in ids
            ]
        for new, old in PRIMARY_CONTRASTS:
            m = metric["cohorts"][co]["contrasts"][new + " minus " + old]
            verify_pair(m, ids, wins[new], wins[old])
    filt = read(OUT / "original_filter_comparison.json")
    original = read(BASE_OUT / "diagnostics/original_filter_comparison.json")
    raw = {r["task_id"]: r for r in lines(OUT / "original_filter_p1_episodes.jsonl")}
    prim = {r["task_id"]: r for r in lines(OUT / "eval_full_p1.jsonl")}
    assert (
        filt["source_p0_sha256"]
        == filehash(BASE_OUT / "diagnostics/original_filter_comparison.json")
        and filt["source_main_p1_sha256"] == filehash(OUT / "eval_full_p1.jsonl")
        and filt["p0_wins"] == original["filtered_wins"]
    )
    for r, p in zip(filt["games"], original["games"], strict=True):
        tid = r["task_id"]
        assert tid == p["task_id"] and r["p0_filtered_won"] == p["filtered_won"]
        main = prim[tid]
        first = (main["model_calls"] or main["refused_requests"])[0]["request"]
        assert (
            r["main_first_request_sha256"] == sha(packed(first))
            and r["p1_main_won"] == main["success"]
        )
        assert (
            r["reused"]
            == (tid not in raw)
            == (r["main_first_request_sha256"] == r["filtered_first_request_sha256"])
        )
        if r["reused"]:
            assert (
                r["p1_filtered_won"] == main["success"]
                and r["primary_ids"] == r["filtered_ids"]
            )
        else:
            ep = raw[tid]
            assert (
                ep["initial"] == main["initial"]
                and ep["selected_ids"] == p["filtered_ids"]
                and ep["success"] == r["p1_filtered_won"]
            )
            calls = ep["model_calls"] or ep["refused_requests"]
            assert (
                sha(packed(calls[0]["request"])) == r["filtered_first_request_sha256"]
            )
            assert (
                ep["success"]
                == (
                    ep["trajectory"][-1]["environment"]
                    if ep["trajectory"]
                    else ep["initial"]
                )["won"]
            )
            for c in calls:
                msg = c["request"]["messages"][0]["content"]
                assert cards["P1"] in msg and all(
                    examples[t] in msg for t in p["filtered_ids"]
                )
    verify_pair(
        metric["original_filter"]["p1_minus_p0"],
        list(prim),
        [r["p1_filtered_won"] for r in filt["games"]],
        [r["p0_filtered_won"] for r in filt["games"]],
    )
    assert (
        len(raw) == filt["rerun"] == 16
        and len(prim) - len(raw) == filt["reused"] == 118
    )
    assert nnew == 908 and len(comparisons) == 262
    print(
        f"Verified P1: 20 new learning calls, 2 isolated learning probes, {nnew} new primary episodes, {ncalls} primary actor responses, {len(raw)} separate filtered episodes."
    )


def first_request(episode):
    return (episode["model_calls"] or episode["refused_requests"])[0]["request"]


def verify_pair(m, ids, new, old):
    positive = [t for t, a, b in zip(ids, new, old) if a and not b]
    negative = [t for t, a, b in zip(ids, new, old) if b and not a]
    assert positive == m["task_ids"]["gain"] and negative == m["task_ids"]["loss"]
    x, y = len(positive), len(negative)
    assert math.isclose(100 * (x - y) / len(ids), m["pp"], abs_tol=1e-10)
    assert math.isclose(
        min(
            1.0,
            2 * sum(math.comb(x + y, k) for k in range(min(x, y) + 1)) / 2 ** (x + y),
        ),
        m["exact_mcnemar_two_sided"],
    )
