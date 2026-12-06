"""Post-seal verification, official environment replay and descriptive admission statistics."""

import argparse
import json
import math
import re
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime

from alf0_actor import advance, initial, parse, settle
from alf0_common import CASES, P, QUEUE, R, W, digest, filehash, now, read, save, seed
from alf0_env import Worker
from alf0_model import SAMPLING, hermetic, listeners
from alf0_run import verify_freeze


def jsonl(path, rows):
    from experiment_runtime.scheduler import publish_bytes

    publish_bytes(
        path,
        (
            "".join(
                json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                for r in rows
            )
        ).encode(),
    )


def seconds(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def dist(xs):
    if not xs:
        return {}
    xs = sorted(xs)
    return {
        k: round(v, 4)
        for k, v in dict(
            n=len(xs),
            min=xs[0],
            mean=statistics.mean(xs),
            median=statistics.median(xs),
            p90=xs[math.ceil(0.9 * len(xs)) - 1],
            max=xs[-1],
        ).items()
    }


def surface(ob):
    return digest(
        [ob["observation"], sorted(ob["admissible"]), ob["won"], ob["score"] or 0]
    )


def verb(cmd):
    if not cmd:
        return None
    return "go" if cmd.lower().startswith("go to ") else cmd.split()[0].lower()


def feedback(text):
    t = text.lower().strip()
    if t == "nothing happens.":
        return "nothing_happens"
    for pat, key in [
        ("you arrive", "arrive"),
        ("you open", "open"),
        ("you close", "close"),
        ("you pick up", "take"),
        ("you move", "place"),
        ("you put", "place"),
        ("you clean", "clean"),
        ("you heat", "heat"),
        ("you cool", "cool"),
        ("you turn", "toggle"),
        ("you are carrying", "inventory"),
        ("you are in", "look"),
        ("on the", "inspect"),
        ("the ", "description"),
    ]:
        if t.startswith(pat):
            return key
    return "other_official_text"


def labeled(cmd, labels):
    v = verb(cmd)
    if cmd and cmd.lower() in ("inventory", "look", "help"):
        return v
    if not cmd:
        return None

    def mask(val):
        val = val.strip().lower()
        if val not in labels:
            kind = next(
                (
                    x
                    for prefix, x in (
                        ("microwave", "heater"),
                        ("fridge", "cooler"),
                        ("sinkbasin", "basin"),
                        ("bathtubbasin", "basin"),
                        ("desklamp", "lamp"),
                        ("floorlamp", "lamp"),
                        ("drawer", "drawer"),
                        ("cabinet", "cabinet"),
                    )
                    if val.startswith(prefix)
                ),
                "entity",
            )
            labels[val] = kind + "#" + str(len(labels) + 1)
        return labels[val]

    for operator in ("look at ", "look under "):
        if cmd.lower().startswith(operator):
            return operator + mask(cmd[len(operator) :])
    if v == "go":
        return "go to " + mask(cmd[6:])
    rest = cmd.split(" ", 1)
    if len(rest) == 1:
        return v
    for sep in (" from ", " with ", " to ", " in ", " on "):
        if sep in rest[1]:
            a, b = rest[1].split(sep, 1)
            return v + " " + mask(a) + sep + mask(b)
    return v + " " + mask(rest[1])


def replay_all():
    hermetic()
    verify_freeze()
    seal = read(W / "seal.json")
    start = time.monotonic()
    for run in QUEUE:
        p = W / "episodes" / run
        assert filehash(p / "result.json") == seal["runs"][run]
        target = W / "verify" / (run + ".json")
        if target.exists():
            assert read(target)["result_sha256"] == seal["runs"][run]
            continue
        t = time.monotonic()
        with Worker("verify-" + run) as e:
            ob = e.call("reset", case=run.split("-")[0])
            assert ob == read(p / "reset.json")
            n = 0
            for f in sorted(p.glob("d*.event.json")):
                ev = read(f)
                assert digest(ob) == ev["before_sha256"]
                if ev["kind"] == "action":
                    ob = e.call("step", command=ev["command"])
                    n += 1
                assert ob == ev["after"], (run, ev["id"])
        save(
            target,
            dict(
                result_sha256=seal["runs"][run],
                reset_equal=True,
                all_responses_equal=True,
                steps=n,
                seconds=time.monotonic() - t,
                utc=now(),
            ),
        )
    print(
        "Twelve frozen worlds independently replayed",
        round(time.monotonic() - start, 2),
        flush=True,
    )


def verify_episode(run, labels):
    path = W / "episodes" / run
    res = read(path / "result.json")
    case, rep = run.split("-")
    m = read(P / "model.lock.json")
    ob = read(path / "reset.json")
    wire = initial(ob)
    start_ob = digest(ob)
    steps = 0
    events = []
    seen = set()
    seen_pairs = set()
    all_ents = set(re.findall(r"\b[a-z]+ \d+\b", ob["observation"]))
    calls = []
    env_s = 0.0
    writes = 0.0
    statuses = []
    latencies = []
    files = sorted(path.glob("d*.event.json"))
    assert [filehash(f) for f in files] == res["source_hashes"]
    for i, f in enumerate(files, 1):
        ev = read(f)
        k = f"d{i:03d}"
        hp = path / "http"
        req = read(hp / (k + ".request.json"))
        rsp = read(hp / (k + ".response.json"))
        meta = read(hp / (k + ".meta.json"))
        assert (
            ev["id"] == k
            and ev["prefix_sha256"] == digest(wire)
            and req["messages"] == wire
        )
        assert (
            req["seed"]
            == ev["seed"]["actual"]
            == seed(f"ALF0-v1|{case}|{rep}|{k}")["actual"]
        )
        assert req["max_tokens"] == m["context"] - meta["counted"] - 1
        assert all(req[key] == val for key, val in SAMPLING.items()) and not set(
            req
        ) & {"tools", "response_format", "stop"}
        assert (
            ev["request_sha256"]
            == meta["request_sha256"]
            == filehash(hp / (k + ".request.json"))
        )
        assert (
            ev["response_sha256"]
            == meta["response_sha256"]
            == filehash(hp / (k + ".response.json"))
        )
        assert (
            meta["usage"] == rsp["usage"]
            and meta["timings"] == rsp["timings"]
            and meta["remote_model_requests"] == 0
        )
        ch = rsp["choices"][0]
        assert not ch["message"].get("reasoning_content")
        kind, cmd = parse(ch)
        raw = ch["message"].get("content") or ""
        assert (
            ev["raw"] == raw
            and (ev["kind"], ev["command"]) == (kind, cmd)
            and ev["before_sha256"] == digest(ob)
        )
        pre = surface(ob)
        after = ev["after"]
        post = surface(after)
        valid = None
        effect = kind
        side = path / (k + ".send.json")
        names = set(re.findall(r"\b[a-z]+ \d+\b", after["observation"]))
        if kind == "action":
            steps += 1
            assert read(side) == dict(id=k, command=cmd, before=digest(ob))
            valid = cmd in ob["admissible"]
            assert valid == ev["admissible_before"]
            fb = feedback(after["observation"])
            if fb == "nothing_happens":
                effect = "rejected_feedback"
            elif not valid:
                effect = "unlisted_other_feedback"
            elif pre == post:
                effect = "listed_same_surface"
            else:
                effect = "listed_changed_surface"
            env_s += ev["env_s"]
        else:
            assert not side.exists() and ob == after
            fb = "no_dispatch"
        assert ev["steps"] == steps
        same_context = (pre, cmd) in seen_pairs if cmd else False
        events.append(
            dict(
                run=run,
                decision=i,
                step=steps,
                kind=kind,
                action=labeled(cmd, labels),
                verb=verb(cmd),
                listed=valid,
                feedback=fb,
                effect=effect,
                same_surface=pre == post,
                same_menu=set(ob["admissible"]) == set(after["admissible"]),
                repeated_command=cmd in seen if cmd else False,
                repeated_at_same_visible_state=same_context,
                new_visible_entities=len(names - all_ents),
                won=after["won"],
                done=after["done"],
                score=after["score"],
                event_sha256=filehash(f),
                http_s=round(meta["http_s"], 4),
                env_s=round(ev["env_s"], 5),
            )
        )
        if cmd:
            seen.add(cmd)
            seen_pairs.add((pre, cmd))
        all_ents.update(names)
        writes += (
            meta.get("request_and_dispatch_write_s", 0)
            + meta.get("response_write_s", 0)
            + read(path / (k + ".write.json"))["seconds"]
        )
        statuses.append(settle(after, i, steps, kind))
        ob = after
        wire = advance(wire, raw, kind, after)
        calls.append(meta)
        latencies.append(ev["seconds_before_event_write"])
    assert all(s is None for s in statuses[:-1])
    if res["status"] != "technical_unknown":
        assert statuses[-1] == res["status"] and res["won"] == ob["won"]
        assert len(list((path / "http").glob("*.dispatch.json"))) == len(files)
    assert steps == res["steps"] and len(files) == res["decisions"]
    grade = read(W / "verify" / (run + ".json"))
    assert grade["steps"] == steps and grade["all_responses_equal"]
    sysfiles = sorted((W / "system").glob(run + "-*.json"))
    system = [read(f) for f in sysfiles]
    samples = [r for s in system for r in s["samples"]]
    recoveries = [read(f) for f in sorted(path.glob("resume-*.json"))]
    recoveries_after_reject = sum(
        events[j]["effect"] == "rejected_feedback"
        and events[j + 1]["action"] != events[j]["action"]
        and events[j + 1]["listed"] is True
        for j in range(len(events) - 1)
    )
    row = dict(
        run=run,
        case=case,
        repeat=rep,
        status=res["status"],
        won=res["won"],
        decisions=res["decisions"],
        env_steps=steps,
        listed=sum(e["listed"] is True for e in events),
        unlisted=sum(e["listed"] is False for e in events),
        format_errors=sum(e["kind"] == "format" for e in events),
        reject_feedback=sum(e["effect"] == "rejected_feedback" for e in events),
        repeats=sum(e["repeated_command"] for e in events),
        same_state_repeats=sum(e["repeated_at_same_visible_state"] for e in events),
        same_surface_steps=sum(
            e["same_surface"] and e["kind"] == "action" for e in events
        ),
        recovery_next_listed_different=recoveries_after_reject,
        terminal_decision=len(events),
        wall_s=round(seconds(res["start_utc"], res["end_utc"]), 4),
        model_load_s=round(sum(s["load_s"] for s in system), 4),
        env_step_s=round(env_s, 4),
        timed_journal_writes_s=round(writes, 4),
        model_http_s=round(sum(c["http_s"] for c in calls), 4),
        prompt_s=round(sum(c["timings"]["prompt_ms"] for c in calls) / 1000, 4),
        decode_s=round(sum(c["timings"]["predicted_ms"] for c in calls) / 1000, 4),
        input_tokens=sum(c["usage"]["prompt_tokens"] for c in calls),
        generated_tokens=sum(c["usage"]["completion_tokens"] for c in calls),
        uncached_tokens=sum(c["timings"]["prompt_n"] for c in calls),
        cached_tokens=sum(c["timings"]["cache_n"] for c in calls),
        max_input_tokens=max((c["counted"] for c in calls), default=0),
        step_wall_seconds=dist(latencies),
        private_bytes=sum(f.stat().st_size for f in path.rglob("*") if f.is_file()),
        start_utc=res["start_utc"],
        end_utc=res["end_utc"],
        actual_resumes=len(recoveries),
        resume_s=sum(x["seconds"] for x in recoveries),
        verification_replay_s=round(grade["seconds"], 4),
        reset_sha256=start_ob,
        rss_peak_bytes=max(
            (x.get("generator_rss_bytes", 0) for x in samples), default=0
        ),
        ram_available_min=min(x["ram_available"] for x in samples),
        pagefile_used_peak=max(x["pagefile_used"] for x in samples),
        vram_peak_mib=max(x["vram_mib"] for x in samples),
        gpu_peak_pct=max(x["gpu_pct"] for x in samples),
        cpu_peak_pct=max(x["cpu_pct"] for x in samples),
        n_samples=len(samples),
        pcie_widths=sorted({x["pcie_width"] for x in samples}),
        max_pcie_gen=max(x["pcie_gen"] for x in samples),
    )
    row["other_wall_s"] = round(
        row["wall_s"]
        - row["model_load_s"]
        - row["model_http_s"]
        - row["env_step_s"]
        - row["timed_journal_writes_s"],
        4,
    )
    return row, events, calls


def build():
    hermetic()
    verify_freeze()
    seal = read(W / "seal.json")
    rows = []
    events = []
    calls = []
    pairs = []
    byrun = {}
    labels = defaultdict(dict)
    for run in QUEUE:
        assert filehash(W / "episodes" / run / "result.json") == seal["runs"][run]
        row, evs, cs = verify_episode(run, labels[run.split("-")[0]])
        rows.append(row)
        events.extend(evs)
        calls.extend(cs)
        byrun[run] = evs
    for case in CASES:
        a, b = (next(r for r in rows if r["run"] == f"{case}-r{i}") for i in (1, 2))
        assert a["reset_sha256"] == b["reset_sha256"]
        seq1, seq2 = byrun[a["run"]], byrun[b["run"]]
        n = 0
        for left, right in zip(seq1, seq2):
            if (left["kind"], left["action"]) != (right["kind"], right["action"]):
                break
            n += 1
        group = (
            "unknown"
            if None in (a["won"], b["won"])
            else (
                "both_won"
                if a["won"] and b["won"]
                else "mixed"
                if a["won"] or b["won"]
                else "both_failed"
            )
        )
        pairs.append(
            dict(
                case=case,
                r1=a["status"],
                r2=b["status"],
                group=group,
                shared_actions=n,
                first_divergence=n + 1 if n < min(len(seq1), len(seq2)) else None,
                r1_first=seq1[n] if n < len(seq1) else None,
                r2_first=seq2[n] if n < len(seq2) else None,
            )
        )
    jsonl(R / "task_results.jsonl", rows)
    jsonl(R / "paired_results.jsonl", pairs)
    jsonl(R / "behavior_events.redacted.jsonl", events)
    save(W / "verify/entity-map.json", dict(labels))
    total = {
        k: round(sum(r[k] for r in rows), 5)
        for k in (
            "decisions",
            "env_steps",
            "listed",
            "unlisted",
            "reject_feedback",
            "format_errors",
            "repeats",
            "same_state_repeats",
            "same_surface_steps",
            "recovery_next_listed_different",
            "wall_s",
            "model_load_s",
            "model_http_s",
            "env_step_s",
            "timed_journal_writes_s",
            "other_wall_s",
            "prompt_s",
            "decode_s",
            "input_tokens",
            "generated_tokens",
            "uncached_tokens",
            "cached_tokens",
            "private_bytes",
            "actual_resumes",
            "verification_replay_s",
        )
    }
    wall = seconds(rows[0]["start_utc"], rows[-1]["end_utc"])
    assert all(
        seconds(rows[i]["end_utc"], rows[i + 1]["start_utc"]) >= 0
        for i in range(len(rows) - 1)
    )
    status = Counter(r["status"] for r in rows)
    save(
        R / "runtime_metrics.json",
        dict(
            total=total,
            attempts=12,
            independent_games=6,
            status=dict(status),
            grouped=dict(Counter(p["group"] for p in pairs)),
            wins_by_repeat={
                rep: sum(r["won"] is True for r in rows if r["repeat"] == rep)
                for rep in ("r1", "r2")
            },
            games_with_win=sum("won" in (p["r1"], p["r2"]) for p in pairs),
            games_with_failure=sum(
                any(
                    s in ("agent_stop", "budget_exhausted", "env_terminal_not_won")
                    for s in (p["r1"], p["r2"])
                )
                for p in pairs
            ),
            span_s=round(wall, 4),
            queue_gaps_s=round(wall - total["wall_s"], 4),
            per_episode_s=dist([r["wall_s"] for r in rows]),
            per_decision_http_s=dist([m["http_s"] for m in calls]),
            per_dispatched_step_s=dist(
                [e["env_s"] for e in events if e["kind"] == "action"]
            ),
            weighted_prefill_tok_s=round(
                total["uncached_tokens"] / total["prompt_s"], 3
            ),
            weighted_decode_tok_s=round(
                total["generated_tokens"] / total["decode_s"], 3
            ),
            max_actual_prompt_tokens=max(r["max_input_tokens"] for r in rows),
            peak_vram_mib=max(r["vram_peak_mib"] for r in rows),
            minimum_host_free_ram_bytes=min(r["ram_available_min"] for r in rows),
            peak_host_pagefile_used_bytes=max(r["pagefile_used_peak"] for r in rows),
            peak_generator_rss_bytes=max(r["rss_peak_bytes"] for r in rows),
            telemetry_samples=sum(r["n_samples"] for r in rows),
            extrapolated_minutes={
                str(n): round(n * total["wall_s"] / 12 / 60, 2) for n in (60, 120)
            },
        ),
    )
    buckets = {}
    for label, folder in (
        ("placement", W / "http/calibration"),
        ("live_smoke", W / "http/smoke"),
    ):
        recs = [read(p) for p in folder.glob("*.meta.json")]
        buckets[label] = dict(
            model_requests=len(recs),
            prompt_tokens=sum(c["usage"]["prompt_tokens"] for c in recs),
            completion_tokens=sum(c["usage"]["completion_tokens"] for c in recs),
            http_s=round(sum(c["http_s"] for c in recs), 4),
        )
    buckets["formal"] = dict(
        model_requests=len(calls),
        prompt_tokens=total["input_tokens"],
        completion_tokens=total["generated_tokens"],
        http_s=total["model_http_s"],
    )
    assert sum(
        len(list((W / "episodes" / q / "http").glob("*.response.json"))) for q in QUEUE
    ) == len(calls)
    save(
        R / "cost_summary.json",
        dict(
            by_phase=buckets,
            model_requests=sum(i["model_requests"] for i in buckets.values()),
            remote_model_requests=0,
            remote_api_usd=0,
            purchased_compute_usd=0,
            model_judge_calls=0,
            electricity_kwh=None,
            official_environment_replay_steps=total["env_steps"],
            protocol_guard_rejection_was_local=True,
        ),
    )
    assert not listeners()
    print(
        "Verified",
        total["decisions"],
        "model decisions and",
        total["env_steps"],
        "environment steps",
        dict(status),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("replay", "build"))
    {"replay": replay_all, "build": build}[parser.parse_args().mode]()
