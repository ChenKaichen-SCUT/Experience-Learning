"""Seal-aware population summaries, natural case packets and diagnostic contrasts."""

import random
import statistics
import sys
from datetime import datetime, timezone
from collections import Counter, defaultdict
from unittest.mock import patch

from alf1_common import (
    CASES,
    FAILS,
    P,
    R,
    W,
    classify,
    digest,
    filehash,
    kind,
    now,
    read,
    save,
    schedule,
    slot,
    totals,
)
from alf1_metrics import compare, episode_metrics, snapshot
from alf1_replay import verify_history
from alf1_run import sealed
from analyze_alf0 import dist, jsonl, seconds


def baseline_audit():
    rows = sealed("main_seal")
    output = W / "baseline-audit.json"
    if output.exists():
        assert read(output)["seal"] == filehash(P / "main_seal.json")
        return
    with patch(
        "alf0_model.server_request", side_effect=AssertionError("no inference in audit")
    ):
        v = [verify_history(r) for r in rows]
    save(output, dict(utc=now(), seal=filehash(P / "main_seal.json"), runs=v))
    print("sealed main receipt histories verified", len(v), flush=True)


def summary(rows):
    t = totals(rows)
    w, f, u = t["wins"], t["failures"], t["unknown"]
    n = t["n"]
    t.update(
        scored=w + f,
        win_over_planned=w / n if n else None,
        win_over_scored=w / (w + f) if w + f else None,
        unknown_bounds=[w / n, (w + u) / n] if n else None,
    )
    return t


def family_summary(rows, games):
    vals = [g["win_over_scored"] for g in games if g["win_over_scored"] is not None]
    return dict(
        **summary(rows),
        game_counts=dict(Counter(g["class"] for g in games)),
        games=len(games),
        ever_win=sum(bool(g["wins"]) for g in games),
        ever_fail=sum(bool(g["failures"]) for g in games),
        game_rate_mean=statistics.mean(vals) if vals else None,
        game_rate_median=statistics.median(vals) if vals else None,
    )


def compute_groups(scopes):
    pergame = []
    perfamily = []
    perrepeat = []
    overall = {}
    for scope, rows in scopes.items():
        games = []
        for c in CASES:
            items = [r for r in rows if r["case"] == c]
            if not items:
                continue
            wins = [r["steps"] for r in items if r["status"] == "won"]
            g = dict(
                scope=scope,
                case=c,
                kind=kind(c),
                **summary(items),
                **{"class": classify(items)},
                win_runs=[r["run"] for r in items if r["status"] == "won"],
                shortest_win_steps=min(wins, default=None),
                failure_steps=[r["steps"] for r in items if r["status"] in FAILS],
                listed=sum(r["listed"] for r in items),
                steps=sum(r["steps"] for r in items),
                format_errors=sum(r["format_errors"] for r in items),
                nothing=sum(r["nothing"] for r in items),
                repeat_commands=sum(r["repeat_commands"] for r in items),
                same_surface=sum(r["unchanged"] for r in items),
                env_s=sum(r["env_s"] for r in items),
                model_s=sum(r["http_s"] for r in items),
                runs={r["run"]: r["status"] for r in items},
            )
            games.append(g)
        pergame.extend(games)
        for k in range(1, 7):
            subset = [r for r in rows if r["kind"] == k]
            perfamily.append(
                dict(
                    scope=scope,
                    kind=k,
                    **family_summary(subset, [g for g in games if g["kind"] == k]),
                )
            )
        for rep in sorted({r["repeat"] for r in rows}):
            perrepeat.append(
                dict(
                    scope=scope,
                    repeat=rep,
                    **summary([r for r in rows if r["repeat"] == rep]),
                )
            )
        overall[scope] = family_summary(rows, games)
    return pergame, perfamily, perrepeat, overall


def opportunities(a, b, trace, private):
    good, bad = trace[a], trace[b]
    source = private[a]
    fsource = private[b]
    reset = read(W / "episodes" / b / "reset.json")
    before = [reset] + [e["after"] for e in fsource[:-1]]
    matches = []
    for e, se in zip(good, source, strict=True):
        if not (e["goal_events"] or e["target_pickup_newly_listed"]):
            continue
        cmd = se["command"]
        if not cmd or not e["listed"]:
            continue
        possible = []
        for j, (f, pre) in enumerate(zip(bad, before, strict=True)):
            if (
                f["command_sha256"] == e["command_sha256"]
                or cmd not in pre["admissible"]
            ):
                continue
            shared_history = e["prefix_sha256"] == f["prefix_sha256"]
            shared_surface = e["pre_surface"] == f["pre_surface"]
            shared_full = e["before_sha256"] == f["before_sha256"]
            quality = (
                3
                if shared_history and shared_full
                else 2
                if shared_full
                else 1
                if shared_surface
                else 0
            )
            possible.append(
                (
                    quality,
                    -j,
                    dict(
                        success=snapshot(e),
                        failure=snapshot(f),
                        same_full_return=shared_full,
                        same_history=shared_history,
                        same_surface=shared_surface,
                        same_command_available=True,
                        later_chosen_on_failure=any(
                            x["command_sha256"] == e["command_sha256"]
                            for x in bad[j + 1 :]
                        ),
                        observed_event=e["goal_events"]
                        or ["newly_available_target_pickup"],
                    ),
                )
            )
        if possible:
            matches.append(max(possible, key=lambda x: (x[0], x[1]))[2])
    return matches


def packets(rows, traces, mapping, pairs):
    from alf1_common import events

    raw = {r["run"]: events(r["run"]) for r in rows}
    out = []
    for c in CASES:
        rr = [r for r in rows if r["case"] == c]
        wins = sorted(
            [r for r in rr if r["status"] == "won"],
            key=lambda r: (r["decisions"], r["steps"], r["repeat"]),
        )
        fails = sorted(
            [r for r in rr if r["status"] in FAILS], key=lambda r: r["repeat"]
        )
        case = dict(
            case=c,
            kind=kind(c),
            classification=classify(rr),
            reset_sha256=rr[0]["reset_sha256"],
            floor_cluster=mapping[c]["floor_cluster"],
            attempts=[
                dict(
                    run=r["run"],
                    seed=r["run_seed"],
                    outcome=r["status"],
                    decisions=r["decisions"],
                    steps=r["steps"],
                    verified_progress=r["goal_progress"],
                    result_sha256=r["source_result_sha256"],
                )
                for r in rr
            ],
            distinct_command_paths=len(
                {
                    digest([(e["kind"], e["command_sha256"]) for e in traces[r["run"]]])
                    for r in rr
                }
            ),
            comparisons=[],
            matched_natural_opportunity=False,
        )
        if wins and fails:
            a = wins[0]["run"]
            for f in fails:
                b = f["run"]
                pair = next(p for p in pairs if set(p["runs"]) == {a, b})
                matched = opportunities(a, b, traces, raw)
                case["comparisons"].append(
                    dict(shortest_win=a, failure=b, pair=pair, opportunities=matched)
                )
                if any(m["same_full_return"] for m in matched):
                    case["matched_natural_opportunity"] = True
        out.append(case)
    return out


def diagnosed(diag, traces, g):
    ix = {r["run"]: r for r in diag}
    m = g["menu"]
    menus = []

    def short(r):
        return {
            k: r[k]
            for k in (
                "run",
                "status",
                "decisions",
                "steps",
                "off_menu_rejected",
                "listed",
                "nothing",
                "unchanged",
                "longest_legal_stagnation",
                "first_target_progress",
                "goal_progress",
                "wall_s",
                "local_generations",
                "generated_tokens",
                "run_seed",
            )
        }

    if m["decision"] == "open":
        for c in [*m["failure_games"], m["control"]]:
            free, menu = [ix[f"{c}-menu-{arm}"] for arm in ("free", "menu")]
            role = "control" if c == m["control"] else "target"
            fs, ms = free["status"], menu["status"]
            label = (
                "unknown"
                if "technical_unknown" in (fs, ms)
                else "both_win"
                if fs == ms == "won"
                else "loss_to_win"
                if ms == "won"
                else "win_to_loss"
                if fs == "won"
                else "both_fail"
            )
            menus.append(
                dict(
                    case=c,
                    role=role,
                    qualifying_run=m["eligible"][c][0] if role == "target" else None,
                    outcome=label,
                    free=short(free),
                    menu=short(menu),
                    delta_rejected=menu["off_menu_rejected"]
                    - free["off_menu_rejected"],
                    full_current_menu_only_verified=True,
                    paired_seeds_verified=free["run_seed"] == menu["run_seed"],
                )
            )
    else:
        menus = [dict(status="not_started", reason=m["decision"])]
    prefixes = []
    for p in g["prefixes"]:
        c = p["case"]
        arms = {}
        for arm in ("a", "b"):
            r = ix[f"{c}-prefix-{arm}"]
            e = traces[r["run"]][p["decision"] - 1]
            assert e["origin"] == "forced_action"
            arms[arm] = dict(
                **short(r),
                forced=snapshot(e),
                remaining_decisions_after_force=50 - e["d"],
                remaining_env_steps_after_force=50 - e["step"],
                autonomous_continuation_calls=r["local_generations"],
            )
        prefixes.append(
            dict(
                **p,
                arms=arms,
                final_change=arms["a"]["status"] != arms["b"]["status"],
                paired_seed_verified=arms["a"]["run_seed"] == arms["b"]["run_seed"],
            )
        )
    if not prefixes:
        prefixes = [dict(status="not_started", reason="no_qualifying_natural_prefix")]
    return menus, prefixes


def behavior(rows, traces):
    def any_goal(r, es):
        delivered = [e for e in es if e["distinct_target_delivered"]]
        return len(delivered) >= 2 and any(
            e["revisit"] and delivered[0]["d"] < e["d"] < delivered[-1]["d"] for e in es
        )

    rules = {
        "same_rejection_at_least_3": lambda r, e: r["longest_rejected_command"][
            "length"
        ]
        >= 3,
        "noncanonical_form_rejected": lambda r, e: r["noncanonical_reject"] > 0,
        "legal_unchanged_streak_at_least_3": lambda r, e: r["longest_legal_stagnation"][
            "length"
        ]
        >= 3,
        "look_loop_with_travel_available": lambda r, es: any(
            all(
                x["listed"]
                and x["observable_same"]
                and x["action"] == "look"
                and x["legal_travel_options"] > 0
                for x in es[i : i + 3]
            )
            for i in range(len(es) - 2)
        ),
        "adjusts_after_rejection": lambda r, e: r["changed_after_refusal"] > 0,
        "held_item_blocks_target_pickup": lambda r, e: r["hand_precondition"] > 0,
        "previously_available_command_later_rejected": lambda r, e: r[
            "previously_available_rejections"
        ]
        > 0,
        "target_pickup_listed_at_least_once": lambda r, e: r["first_target_option"]
        is not None,
        "obtained_attested_goal_progress": lambda r, e: r["first_target_progress"]
        is not None,
        "return_between_two_verified_deliveries": any_goal,
        "no_new_position_ever_reached": lambda r, e: r["new_destinations"] == 0,
    }
    out = {}
    for label, test in rules.items():
        match = [r for r in rows if test(r, traces[r["run"]])]
        out[label] = dict(
            n_runs=len(match),
            games=sorted({r["case"] for r in match}),
            wins=[r["run"] for r in match if r["status"] == "won"],
            failures=[r["run"] for r in match if r["status"] in FAILS],
        )
    return out


def aggregate_time(rows):
    if not rows:
        return dict(runs=0, local_generations=0, wall_s=0)
    keys = (
        "decisions",
        "steps",
        "local_generations",
        "input_tokens",
        "generated_tokens",
        "cached_tokens",
        "uncached_tokens",
        "load_s",
        "http_s",
        "prefill_s",
        "decode_s",
        "env_s",
        "write_s",
        "other_s",
    )
    out = {k: sum(r[k] for r in rows) for k in keys}
    out.update(
        runs=len(rows),
        start=min(r["start_utc"] for r in rows),
        end=max(r["end_utc"] for r in rows),
        run_wall_sum_s=sum(r["wall_s"] for r in rows),
        episode_wall_s=dist([r["wall_s"] for r in rows]),
        peak_gpu_mib=max(
            (r["gpu_peak_mib"] for r in rows if r["gpu_peak_mib"] is not None),
            default=None,
        ),
        peak_gpu_c=max(
            (r["gpu_peak_c"] for r in rows if r["gpu_peak_c"] is not None), default=None
        ),
        min_available_ram=min(
            (r["ram_min_bytes"] for r in rows if r["ram_min_bytes"] is not None),
            default=None,
        ),
        max_prompt=max(r["max_input_tokens"] for r in rows),
    )
    out["wall_s"] = seconds(out["start"], out["end"])
    out["between_s"] = out["wall_s"] - out["run_wall_sum_s"]
    return out


def build():
    baseline_audit()
    from alf1_common import OLD

    main = sealed("main_seal")
    diagnostic = sealed("diagnostic_seal")
    gate = read(P / "diagnostic_gate.json")
    replay = read(R / "replay_verification.json")
    assert replay["runs_verified"] == len(main) + len(diagnostic)
    sample = read(P / "sample_manifest.json")
    mapping = read(W / "selected/selected.json")
    labels = defaultdict(dict)
    rows = []
    traces = {}
    for rec in main + diagnostic:
        row, trace = episode_metrics(rec, labels[rec["case"]], mapping)
        rows.append(row)
        traces[row["run"]] = trace
    mainrows = rows[: len(main)]
    diag = rows[len(main) :]
    phase = {
        p: [r for r in rows if r["phase"] == p]
        for p in ("core", "reserve", "menu", "prefix")
    }
    scopes = {"core": phase["core"], "cumulative": mainrows}
    if phase["reserve"]:
        scopes["reserve"] = phase["reserve"]
    games, families, repeats, overall = compute_groups(scopes)
    main_by = {r["run"]: r for r in mainrows}
    planned = [
        {
            **slot(n),
            "status": main_by[n]["status"]
            if n in main_by
            else "not_started_gate_closed",
            "world_seed": 1729,
            "run_seed": s["run_seed"],
        }
        for n, s in zip(schedule(), sample["queue"], strict=True)
    ]
    pairs = [
        p
        for c in CASES
        for p in compare([r for r in mainrows if r["case"] == c], traces)
    ]
    cases = packets(mainrows, traces, sample["games"], pairs)
    menus, prefixes = diagnosed(diag, traces, gate)
    jsonl(R / "task_results.jsonl", rows)
    jsonl(R / "planned_slots.jsonl", planned)
    jsonl(R / "per_game.jsonl", games)
    jsonl(R / "per_family.jsonl", families)
    jsonl(R / "per_repeat.jsonl", repeats)
    jsonl(R / "pair_results.jsonl", pairs)
    jsonl(R / "case_packets.jsonl", cases)
    jsonl(R / "menu_pairs.jsonl", menus)
    jsonl(R / "prefix_interventions.jsonl", prefixes)
    jsonl(
        R / "behavior_events.redacted.jsonl",
        (e for r in rows for e in traces[r["run"]]),
    )
    save(R / "behavior_summary.json", behavior(mainrows, traces))
    sums = {
        k: sum(r[k] for r in mainrows)
        for k in (
            "steps",
            "listed",
            "unlisted",
            "format_errors",
            "stops",
            "nothing",
            "off_menu_rejected",
            "listed_nothing",
            "off_menu_other_feedback",
            "repeat_commands",
            "repeat_same_surface",
            "unchanged",
            "changed_after_refusal",
            "comparable_after_refusal",
            "hand_precondition",
            "previously_available_rejections",
        )
    }
    ci_rng = random.Random(1206)
    rates = [
        [g["win_over_scored"] for g in games if g["scope"] == "core" and g["kind"] == k]
        for k in range(1, 7)
    ]
    ci = None
    if all(None not in group for group in rates):
        means = sorted(
            sum(sum(ci_rng.choices(gr, k=5)) for gr in rates) / 30 for _ in range(10000)
        )
        ci = [means[249], means[9749]]
    floors = defaultdict(list)
    for g in games:
        if g["scope"] == "core":
            floors[sample["games"][g["case"]]["floor_cluster"]].append(
                g["win_over_scored"]
            )
    core_pairs = [p for p in pairs if not any(run.endswith("-r4") for run in p["runs"])]
    save(
        R / "outcome_summary.json",
        dict(
            groups=overall,
            core_divergence=dict(
                pairs=len(core_pairs),
                diverging_pairs=sum(not p["identical_commands"] for p in core_pairs),
                different_command_games=sorted(
                    {p["case"] for p in core_pairs if not p["identical_commands"]}
                ),
            ),
            core_equal_floor_sensitivity=dict(
                n=len(floors),
                average_game_rate_by_floor={
                    k: statistics.mean(x for x in vs if x is not None)
                    if any(x is not None for x in vs)
                    else None
                    for k, vs in floors.items()
                },
            ),
            primary_stratified_game_bootstrap=dict(
                seed=1206, draws=10000, descriptive_95=ci
            ),
            action_totals=sums,
            distinct_paths_by_case={
                c["case"]: c["distinct_command_paths"] for c in cases
            },
            natural_mixed_games=[
                c["case"] for c in cases if c["classification"] == "mixed"
            ],
            same_return_opportunity_games=[
                c["case"] for c in cases if c["matched_natural_opportunity"]
            ],
            pairs=len(pairs),
            diverging_pairs=sum(not p["identical_commands"] for p in pairs),
            games_with_action_divergence=sum(
                c["distinct_command_paths"] > 1 for c in cases
            ),
        ),
    )
    runtime = {k: aggregate_time(v) for k, v in phase.items()}
    runtime["all_main"] = aggregate_time(mainrows)
    eng = read(W / "prep/http/smoke.meta.json")
    eng_placement = read(next((W / "system").glob("engineering-*.json")))
    # Windows creation time of the first official catalog worker, before any new generation.
    catalog_stats = [f.stat() for f in (W / "worker_logs").glob("alf1-catalog-*.log")]
    stamp = min(getattr(st, "st_birthtime", st.st_ctime) for st in catalog_stats)
    first_worker_utc = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
    runtime["engineering_generation"] = dict(
        calls=1,
        http_s=eng["http_s"],
        usage=eng["usage"],
        timings=eng["timings"],
        load_s=eng_placement["load_s"],
        first_worker_utc=first_worker_utc,
        preflight_wall_first_worker_to_freeze_s=seconds(
            first_worker_utc, read(P / "freeze.json")["utc"]
        ),
    )
    runtime["fresh_replay"] = dict(
        wall_s=replay["wall_s"],
        calls=0,
        steps=replay["steps"],
        per_run_s=[d["seconds"] for d in replay["runs"]],
    )
    save(R / "runtime_metrics.json", runtime)
    dispatches = sum(
        1
        for r in rows
        for _ in (W / "episodes" / r["run"] / "http").glob("*.dispatch.json")
    )
    eng_dispatches = len(list((W / "prep/http").glob("*.dispatch.json")))
    assert (
        dispatches == sum(r["local_generations"] for r in rows) and eng_dispatches == 1
    )
    save(
        R / "cost_summary.json",
        dict(
            local_generations=dispatches + eng_dispatches,
            local_by_phase={
                **{k: v["local_generations"] for k, v in runtime.items() if k in phase},
                "engineering": 1,
                "postseal_replay": 0,
            },
            prompt_tokens=eng["usage"]["prompt_tokens"]
            + sum(r["input_tokens"] for r in rows),
            generated_tokens=eng["usage"]["completion_tokens"]
            + sum(r["generated_tokens"] for r in rows),
            remote_model_requests=0,
            model_judge_requests=0,
            api_fees=0,
            purchased_compute=0,
            electricity_kwh=None,
            earliest_main=min(r["start_utc"] for r in mainrows),
            last_diagnostic_or_main=max(r["end_utc"] for r in rows),
            old_release=filehash(OLD / "seal.json"),
        ),
    )
    print(
        "verified result tables",
        len(mainrows),
        len(diag),
        len(pairs),
        "pairs",
        flush=True,
    )


if __name__ == "__main__":
    {"baseline-audit": baseline_audit, "build": build}[sys.argv[1]]()
