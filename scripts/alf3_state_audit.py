"""Offline, independent receipt checks before the first ALF3 model decision."""

import time
from collections import Counter
from statistics import mean
from unittest.mock import patch
from alf0_actor import advance
from alf2r_local import count, tokens
from alf3_common import (
    P,
    R,
    ROOT,
    W,
    W1,
    WR,
    events,
    read,
    save,
    filehash,
    sha,
    digest,
    now,
    serving,
    sample_seed,
    initial_wire,
    jsonl,
)
from alf3_state import Record, state_at, visible
from alf3_wire import ordinary


def gold_value(s, key, e):
    g = s.goal
    if key in ("target", "quantity"):
        return g[key]
    if key in ("holding", "location"):
        v = getattr(s, key)
        return v[0] if v else None
    if key == "treats":
        return sorted(o + "|" + op for o, op in s.treatments)
    if key == "current":
        return sorted(
            o + "|" + dst
            for o, (dst, _) in s.placements.items()
            if o.split()[0] == g["target"] and dst.split()[0] == g["destination"]
        )
    if key == "destination_deliveries":
        return sum(
            dst.split()[0] == g["destination"] and o.split()[0] == g["target"]
            for o, dst, _ in s.place_history
        )
    if key == "lamps":
        return sorted(
            o + "|" + on + "|" + (pos[0] if pos else "unknown")
            for o, (on, pos, d) in s.lamps.items()
        )
    if key == "feedback":
        return s.feedback[0]
    if key == "unknown_target_position":
        return not s.extract()["targets"]
    if key == "official_win":
        return e["after"]["won"]
    raise KeyError(key)


def audit():
    if (R / "state_audit.json").exists():
        return
    start = time.perf_counter()
    keys = read(W / "audit/annotated_keys.json")
    assert (
        filehash(W / "audit/annotated_keys.json")
        == read(P / "historical_keys.lock.json")["private_sha256"]
    )
    by = {(k["run"], k["d"]): k for k in keys}
    checks = []
    failures = []
    coverage = Counter()
    bins = Counter()
    measures = []
    source_rows = []
    worst = []
    max_block = ("", "")
    for repo, stage, seal_name in [
        (W1, "alf1", "main_seal"),
        (WR, "alf2_r", "main_seal"),
    ]:
        sealed = read(ROOT / "protocol" / stage / (seal_name + ".json"))["files"]
        for run, h in sorted(sealed.items()):
            folder = repo / "episodes" / run
            assert filehash(folder / "result.json") == h
            res = read(folder / "result.json")
            base = read(folder / "reset.json")
            text = base["observation"]
            es = events(folder)
            record = Record(text)
            turns = []
            assert len(es) == len(res["source_hashes"]) == res["decisions"]
            raw = initial_wire(base, "T")
            before = digest(base)
            official = base
            provenance = [sha(text.encode())]
            for d in range(len(es) + 1):
                if d:
                    e = es[d - 1]
                    assert (
                        filehash(folder / (e["id"] + ".event.json"))
                        == res["source_hashes"][d - 1]
                    )
                    assert e["before_sha256"] == digest(official)
                    official = e["after"]
                    before = digest(e)
                    turn = ordinary(e)
                    turns.append(turn)
                    old = (
                        record.holding,
                        record.location,
                        dict(record.placements),
                        dict(record.treatments),
                        dict(record.lamps),
                    )
                    t = time.perf_counter()
                    record.add(turn)
                    measures.append(time.perf_counter() - t)
                    provenance.append(sha(turn.feedback.encode()))
                    if turn.kind != "action" or turn.feedback == "Nothing happens.":
                        assert old == (
                            record.holding,
                            record.location,
                            record.placements,
                            record.treatments,
                            record.lamps,
                        )
                    raw = advance(raw, e["raw"], e["kind"], e["after"])
                if (run, d) in by:
                    k = by[run, d]
                    assert k["source"] == filehash(
                        folder / (f"d{d:03}.event.json" if d else "reset.json")
                    )
                    for field, v in k["expected"].items():
                        got = (
                            all(x not in record.seen for x in v)
                            if field == "not_seen"
                            else gold_value(record, field, es[d - 1] if d else None)
                        )
                        good = got == (True if field == "not_seen" else v)
                        result = {
                            "run": run,
                            "d": d,
                            "field": field,
                            "pass": good,
                            "source": k["source"],
                            "expected_sha256": digest(v),
                        }
                        checks.append(result)
                        if not good:
                            failures.append(result)
                if d == len(es):
                    break
                independently = state_at(text, turns)
                assert (
                    record.extract() == independently.extract()
                    and record.evidence() == independently.evidence()
                )
                assert all(
                    int(i) <= d and provenance[int(i)] == h
                    for i, h in record.evidence().items()
                )
                rendered = record.render()
                wire, block = visible(raw, "ST", record)
                assert (
                    block == rendered
                    and len(wire) == len(raw)
                    and wire[:-1] == raw[:-1]
                    and "[CURRENT GAME RECORD]" not in str(raw)
                )
                assert visible(raw, "S", record)[1] == block
                size = len(rendered.encode())
                if size > len(max_block[1].encode()):
                    max_block = (run, rendered)
                # A conservative bound on ordinary text PLUS state with template boundary overhead.
                # All cases with a bound reaching capacity are checked exactly by the frozen native template.
                bound = sum(len(m["content"].encode()) + 32 for m in wire) + 160
                if bound >= 16384 or len(worst) < 8 or bound > worst[-1][0]:
                    worst.append((bound, run, d, wire))
                    worst.sort(key=lambda v: -v[0])
                    worst = worst[: max(8, sum(z[0] >= 16384 for z in worst))]
                coverage["prefixes"] += 1
                for label, val in [
                    ("goal", record.goal["target"]),
                    ("target_instance", record.extract()["targets"]),
                    ("location", record.location),
                    ("holding", record.holding),
                    ("treatment", record.treatments),
                    ("placement", record.placements),
                    ("lamp", record.lamps),
                ]:
                    coverage[label + "_known" if val else label + "_unconfirmed"] += 1
                bins[record.feedback[0]] += 1
            assert official["won"] == res["won"]
            source_rows.append(
                dict(
                    run=run,
                    study=stage,
                    decisions=len(es),
                    result_sha256=h,
                    reset_sha256=digest(base),
                    last_event=before,
                )
            )
    assert (
        len(source_rows) == 162
        and coverage["prefixes"] == 6791
        and len({(x["run"], x["d"]) for x in checks}) == len(keys)
    )
    if failures:
        save(
            W / "audit" / ("failed-" + str(time.time_ns()) + ".json"),
            dict(
                checks=checks,
                failures=failures,
                parser=filehash(ROOT / "scripts/alf3_state.py"),
            ),
        )
        raise AssertionError(failures)
    with serving("state-tokenizer"):
        assert tokens((WR / "assets/T.md").read_text(encoding="utf8")) == 291
        exact = [
            dict(run=run, prefix=d, byte_bound=b, actual_input=count(wire))
            for b, run, d, wire in worst
        ]
        assert all(x["actual_input"] < 16383 for x in exact)
        longest = tokens(max_block[1])
    jsonl(R / "state_keys_verified.jsonl", checks)
    jsonl(R / "historical_sources.jsonl", source_rows)
    save(
        R / "state_coverage.json",
        dict(
            scope="actor prefixes in archived natural and formal receipts; unconfirmed means no recorded fact",
            counts=dict(coverage),
            feedback=dict(bins),
            longest_by_bytes={
                "run": max_block[0],
                "bytes": len(max_block[1].encode()),
                "local_tokens": longest,
            },
            max_byte_bound=max(x["byte_bound"] for x in exact),
            exact_capacity_checks=exact,
            mean_incremental_update_ms=1000 * mean(measures),
        ),
    )
    save(
        R / "state_audit.json",
        dict(
            utc=now(),
            archived_runs=162,
            archived_decisions=6791,
            critical_positions=len(keys),
            field_assertions=len(checks),
            field_failures=len(failures),
            incremental_and_full_equal=coverage["prefixes"],
            raw_source_bindings_verified=True,
            source_semantics_scope="independent hand-keyed receipts, plus all-prefix provenance and unchanged-on-refusal checks; no exhaustive semantic gold for every historical noun",
            new_model_generations=0,
            new_environment_steps=0,
            wall_s=time.perf_counter() - start,
        ),
    )


def probes():
    plan = []
    for pid, run, at in [
        ("P01", "C10-T", 9),
        ("P02", "C11-T", 12),
        ("P03", "C24-T", 18),
        ("P04", "C08-T", 4),
    ]:
        f = WR / "episodes" / run
        base = read(f / "reset.json")
        es = events(f)[: at - 1]
        raw = initial_wire(base, "O")
        for e in es:
            raw = advance(raw, e["raw"], e["kind"], e["after"])
        ob = es[-1]["after"]
        s = state_at(base["observation"], [ordinary(e) for e in es])
        plan.append(
            dict(
                probe=pid,
                source=run,
                case=run[:3],
                decision=at,
                prior_steps=sum(e["kind"] == "action" for e in es),
                remaining_decisions=51 - at,
                remaining_steps=50 - sum(e["kind"] == "action" for e in es),
                reset_sha256=digest(base),
                ordinary_sha256=digest(raw[1:]),
                before_sha256=digest(ob),
                state_sha256=sha(s.render().encode()),
                last_source=filehash(f / (es[-1]["id"] + ".event.json")),
                seed=sample_seed("probe", pid, at),
            )
        )
    save(
        P / "probe_plan.json",
        dict(
            utc=now(),
            arms=["O", "T", "S", "ST"],
            prefixes=plan,
            gate="Only authenticity and engineering; local choices cannot gate the holdout.",
        ),
    )


if __name__ == "__main__":
    audit()
    if not (P / "probe_plan.json").exists():
        probes()
