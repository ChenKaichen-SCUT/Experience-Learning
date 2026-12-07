"""Check a published bundle with the Python standard library, without a GPU or Docker."""

from collections import Counter
import csv
import math

from expel_paths import (
    ARMS,
    CONTEXT,
    HERE,
    OUT,
    ROOT,
    filehash,
    lines,
    packed,
    read,
    save,
    sha,
)


def seal():
    manifest = OUT / "release_manifest.json"
    paths = sorted(p for p in OUT.rglob("*") if p.is_file() and p != manifest)
    save(
        manifest,
        dict(
            algorithm="sha256",
            self_excluded=True,
            files={p.relative_to(OUT).as_posix(): filehash(p) for p in paths},
        ),
    )


def verify():
    release = read(OUT / "release_manifest.json")
    for name, want in release["files"].items():
        assert filehash(OUT / name) == want, name
    frozen = read(OUT / "evaluation_freeze.json")
    for folder, entries in [(OUT, frozen["files"]), (HERE, frozen["source_files"])]:
        for name, want in entries.items():
            assert filehash(folder / name) == want, name
    freeze_id = sha(packed(frozen))
    sealed = read(ROOT / "protocol/alf1/core_seal.json")["files"]
    pool = lines(OUT / "experience_pool.jsonl")
    assert len(pool) == len(sealed) == 90 and all(
        r["source_sha256"] == sealed[r["trajectory_id"]] for r in pool
    )
    assert all(r["success"] == r["trajectory"][-1]["won"] for r in pool)
    ids = {r["trajectory_id"]: r for r in pool}
    train_games = {r["game_id"] for r in pool}
    games = read(OUT / "test_manifest.json")["games"]
    test_ids = [g["task_id"] for g in games]
    assert len(test_ids) == len(set(test_ids)) and train_games.isdisjoint(
        g["game_id"] for g in games
    )
    learning = lines(OUT / "learning_trace.jsonl")
    plan = read(OUT / "learning_plan.json")["calls"]
    before = []
    for event, step in zip(learning, plan, strict=True):
        assert event["call_id"] == step["call_id"] and event["rules_before"] == before
        src = [ids[i] for i in step["trajectory_ids"]]
        assert src[0]["success"]
        if step["stage"] == "compare":
            assert (
                len(src) == 2
                and not src[1]["success"]
                and src[0]["reset_sha256"] == src[1]["reset_sha256"]
            )
        else:
            assert 1 <= len(src) <= 8 and all(s["success"] for s in src)
        assert all(r["trajectory_text"] in event["messages"][0]["content"] for r in src)
        assert (
            event["raw_model_output"]
            == event["response"]["choices"][0]["message"]["content"]
        )
        before = event["rules_after"]
    assert before == read(OUT / "final_rules.json")["rules"]
    manual = "\n".join(f"{i}. {r}" for i, (r, n) in enumerate(before, 1))
    docs = read(OUT / "retrieval_catalog.json")["docs"]
    eligible = {t["id"] for d in docs for t in d["trajectories"]}
    assert {t for t in eligible if not t.startswith("static/")} == {
        r["trajectory_id"] for r in pool if r["success"]
    }
    examples = {d["shortest_id"]: d["task"] + "\n" + d["shortest"] for d in docs}
    retrieval = {r["query_task_id"]: r for r in lines(OUT / "retrieval_trace.jsonl")}
    resets = read(OUT / "test_resets.json")
    summary = read(OUT / "metrics_summary.json")
    wins = {}
    calls = 0
    for arm, name in ARMS.items():
        scores = []
        rows = lines(OUT / f"eval_{name}.jsonl")
        assert [r["task_id"] for r in rows] == test_ids
        for row, game in zip(rows, games, strict=True):
            task = row["task_id"]
            assert (
                row["arm"] == arm
                and row["game_id"] == game["game_id"]
                and row["freeze_id"] == freeze_id
            )
            assert sha(packed(row["initial"])) == resets[task]["reset_sha256"]
            assert (
                len(row["trajectory"]) == row["env_steps"] <= 20
                and row["success"]
                == (
                    row["trajectory"][-1]["environment"]
                    if row["trajectory"]
                    else row["initial"]
                )["won"]
            )
            assert row["calls"] == len(row["model_calls"]) and row["used_rules"] == (
                arm in ("E2", "E3")
            )
            q = retrieval[task]
            selected = (
                q["selected_trajectory_ids"]
                if arm in ("E1", "E3")
                else [f"static/{game['task_type']}/{i}" for i in range(2)]
            )
            assert selected == row["selected_ids"] and set(selected) <= eligible
            assert [
                x for s in row["trajectory"] for x in s["model_call_indices"]
            ] + row.get("unexecuted_call_indices", []) == list(
                range(1, row["calls"] + 1)
            )
            ins = outs = 0
            for j, c in enumerate(row["model_calls"]):
                req = c["request"]
                assert (
                    req["temperature"] == 0
                    and req["seed"] == 42
                    and req["max_tokens"] == -1
                )
                assert req["chat_template_kwargs"] == {
                    "enable_thinking": False
                } and req["cache_prompt"] == bool(j)
                prompt = req["messages"][0]["content"]
                assert (manual in prompt) == row["used_rules"] and all(
                    examples[t] in prompt for t in selected
                )
                assert q["query_text"] in prompt
                finish = c["response"]["choices"][0]["finish_reason"]
                if finish != "stop":
                    assert (
                        finish == "length"
                        and row["termination_reason"] == "native_context_exhausted"
                    )
                    assert (
                        j == len(row["model_calls"]) - 1
                        and c["response"] == row["native_capacity_receipt"]["response"]
                    )
                    assert (
                        c["response"]["usage"]["total_tokens"] >= CONTEXT - 1
                        and sha(packed(req))
                        == row["native_capacity_receipt"]["request_sha256"]
                    )
                ins += c["response"]["usage"]["prompt_tokens"]
                outs += c["response"]["usage"]["completion_tokens"]
            assert (ins, outs) == (row["input_tokens"], row["output_tokens"])
            calls += row["calls"]
            scores.append(row["success"])
        wins[arm] = scores
        m = summary["per_arm"][arm]
        assert m["scheduled"] == m["executed"] == len(games) and m["exceptions"] == 0
        assert sum(scores) == m["successes"] and math.isclose(
            sum(scores) / len(scores), m["success_rate"]
        )
    paired = Counter(zip(wins["E0"], wins["E3"]))
    cells = {
        (False, True): "gain",
        (True, False): "loss",
        (False, False): "both_fail",
        (True, True): "both_win",
    }
    for case, label in cells.items():
        assert summary["paired_task_ids"][label] == [
            i for i, a, b in zip(test_ids, wins["E0"], wins["E3"]) if (a, b) == case
        ]
        assert len(summary["paired_task_ids"][label]) == paired[case]
    with (OUT / "task_comparison.csv").open(encoding="utf8", newline="") as source:
        paired_rows = list(csv.DictReader(source))
    assert [r["task_id"] for r in paired_rows] == test_ids
    for i, row in enumerate(paired_rows):
        assert all((row[a + "_success"] == "True") == wins[a][i] for a in ARMS)
    totals = [sum(wins[a]) for a in ARMS]
    e0, e1, e2, e3 = totals
    contrasts = {
        "full_minus_base": e3 - e0,
        "retrieve_minus_base": e1 - e0,
        "insights_minus_base": e2 - e0,
        "rules_with_retrieval": e3 - e1,
        "retrieval_with_rules": e3 - e2,
        "interaction": e3 - e2 - e1 + e0,
    }
    for name, delta in contrasts.items():
        assert math.isclose(
            summary["contrasts"][name]["pp"], 100 * delta / len(games), abs_tol=1e-12
        )
    filtered = read(OUT / "diagnostics/original_filter_comparison.json")
    assert filtered["frozen_e3_sha256"] == filehash(OUT / "eval_full_expel.jsonl")
    changed = [tid for tid in test_ids if retrieval[tid]["length_filter_changed"]]
    fresh = {
        r["task_id"]: r
        for r in lines(OUT / "diagnostics/original_filter_episodes.jsonl")
    }
    assert filtered["n"] == len(games) and filtered["reruns"] == len(changed)
    assert list(fresh) == changed and filtered["reused"] == len(games) - len(changed)
    assert [r["task_id"] for r in filtered["games"]] == test_ids
    for tid, r, baseline in zip(test_ids, filtered["games"], wins["E3"], strict=True):
        q = retrieval[tid]
        assert r["primary_won"] == baseline and r["rerun"] == (tid in fresh)
        assert (
            r["primary_ids"] == q["selected_trajectory_ids"]
            and r["filtered_ids"] == q["original_length_filter_selected"]
        )
        if tid in fresh:
            episode = fresh[tid]
            assert (
                episode["freeze_id"] == freeze_id
                and episode["arm"] == "E3"
                and episode["used_rules"]
            )
            assert (
                episode["selected_ids"] == r["filtered_ids"]
                and sha(packed(episode["initial"])) == resets[tid]["reset_sha256"]
            )
            assert (
                r["filtered_won"]
                == episode["success"]
                == (
                    episode["trajectory"][-1]["environment"]
                    if episode["trajectory"]
                    else episode["initial"]
                )["won"]
            )
            for call in episode["model_calls"]:
                prompt = call["request"]["messages"][0]["content"]
                assert manual in prompt and all(
                    examples[t] in prompt for t in r["filtered_ids"]
                )
        else:
            assert r["filtered_won"] == baseline
    assert filtered["gains"] == [
        r["task_id"]
        for r in filtered["games"]
        if r["filtered_won"] and not r["primary_won"]
    ]
    assert filtered["losses"] == [
        r["task_id"]
        for r in filtered["games"]
        if r["primary_won"] and not r["filtered_won"]
    ]
    assert filtered["primary_wins"] == e3 and filtered["filtered_wins"] == e3 + len(
        filtered["gains"]
    ) - len(filtered["losses"])
    check = read(OUT / "diagnostics/token_recount.json")["groups"]
    assert sum(check[a]["calls"] for a in ARMS) == calls and check["learning"][
        "calls"
    ] == len(learning)
    source_check = OUT / "diagnostics/historical_clean_replay.json"
    if source_check.exists():
        replay = read(source_check)
        src = ids[replay["source_trajectory"]]
        assert (
            replay["game_sha256"] == src["game_sha256"]
            and replay["source_receipt_sha256"] == src["source_sha256"]
        )
        assert sha(packed(replay["reset"])) == src["reset_sha256"]
        assert replay["original_actions"] == [
            s["action"] for s in src["trajectory"] if s["action"]
        ]
        assert [s["command"] for s in replay["replay"]] == replay["walkthrough"]
        assert (
            all(not s["environment"]["won"] for s in replay["replay"][:-1])
            and replay["replay"][-1]["environment"]["won"]
        )
        assert replay["model_calls"] == 0
    b, c = paired[False, True], paired[True, False]
    exact = min(
        1, 2 * sum(math.comb(b + c, k) for k in range(min(b, c) + 1)) / 2 ** (b + c)
    )
    assert math.isclose(exact, summary["mcnemar_exact_two_sided"]["p"])
    with (OUT / "metrics_by_task_type.csv").open(encoding="utf8", newline="") as source:
        for row in csv.DictReader(source):
            sample = [
                won
                for game, won in zip(games, wins[row["arm"]])
                if game["task_type"] == row["task_type"]
            ]
            assert len(sample) == int(row["scheduled"]) and sum(sample) == int(
                row["successes"]
            )
    print(
        f"Verified {len(pool)} source trajectories, {len(learning)} learning calls, {len(games)} held-out games, "
        f"{len(games) * len(ARMS)} official outcomes and {calls} actor requests."
    )
