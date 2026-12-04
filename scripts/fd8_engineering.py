"""Run reproducible admission tests, then audit all formal wire, receipts, budgets and isolation."""

import argparse
import re
import subprocess
import sys

from fd8_common import (
    BASE,
    FD,
    MANUAL,
    ROOT,
    digest,
    init,
    lock,
    read,
    sha,
)
from fd8_metrics import rows


def archives():
    results = {}
    for stage in ("fd5", "fd6", "fd7"):
        path = f"reports/{stage}/manifest.json"
        commit = subprocess.check_output(
            ["git", "log", "-1", "--format=%H", BASE, "--", path], cwd=ROOT, text=True
        ).strip()
        entries = read(ROOT / path)["files"]
        for name, record in entries.items():
            expected = record["sha256"] if isinstance(record, dict) else record
            data = subprocess.check_output(
                ["git", "cat-file", "blob", f"{commit}:{name}"], cwd=ROOT
            )
            if sha(data) != expected:
                raise ValueError(f"{stage} anchored blob mismatch: {name}")
        results[stage] = {"commit": commit, "public_blobs_checked": len(entries)}
    subprocess.run(
        [
            "git",
            "diff",
            "--exit-code",
            BASE,
            "--",
            "reports/fd5",
            "reports/fd6",
            "reports/fd7",
            "protocol/fd5",
            "protocol/fd6",
            "protocol/fd7",
            "assets/fd6",
            "assets/fd7",
            "patches/runtime",
        ],
        cwd=ROOT,
        check=True,
    )
    return lock(FD / "system/archive-check.json", results)


def baseline():
    init()
    subprocess.run(
        [sys.executable, "scripts/verify_parallel_release.py"], cwd=ROOT, check=True
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_parallel_runtime.py",
            "-v",
        ],
        cwd=ROOT,
        check=True,
    )
    path = FD / "system/common-router.json"
    if not path.is_file():
        subprocess.run(
            [
                sys.executable,
                "scripts/verify_parallel_runtime.py",
                "guards",
                "--output",
                str(path),
            ],
            cwd=ROOT,
            check=True,
        )
    guards = read(path)["guards"]
    assert len(guards) == 24 and all(x["same_as_reference"] for x in guards)


def test():
    baseline()
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_fd8.py",
            "-v",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    print(proc.stderr)
    proc.check_returncode()
    assert "\nOK" in proc.stderr and "skipped=" not in proc.stderr
    if not (FD / "system/fd8-tests.json").exists():
        lock(
            FD / "system/fd8-tests.json",
            {
                "passed": True,
                "tests": int(re.search(r"Ran (\d+) tests", proc.stderr)[1]),
                "paid_requests": 0,
            },
        )


def validation():
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_fd8*.py",
            "-v",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    log = proc.stdout + proc.stderr
    tests = [
        line.split()[0]
        for line in log.splitlines()
        if line.startswith("test_") and line.rstrip().endswith("ok")
    ]
    assert len(tests) == 12 and "\nOK" in log and "skipped=" not in log
    return lock(
        FD / "system/extra-validation.json",
        {
            "passed": tests,
            "count": len(tests),
            "scope": "seven FD8 native/engineering guards and five offline analysis checks",
            "paid_calls": 0,
        },
    )


def execution_audit(runs):
    from fd6_runner import experience, schema_for, search_schema
    from fd8_runner import boundary, bundle
    from search_ttl.agent.prompts import render_system_prompt

    allrows = {r["id"]: r for r in rows()}
    pending = matched = prefixes = menus = search = checked_ops = 0
    for r in runs:
        b = boundary(r["case"])
        a = r["arm"]
        local = r["phase"] in ("local", "bundle-base", "bundle-text")
        assets = bundle(a, r["phase"] == "bundle-text")
        schemas = schema_for([] if local else [search_schema()], a, assets)
        assert (
            digest(b["wire"]) == r["base_sha256"]
            and digest(assets) == r["assets_sha256"]
            and digest(schemas) == r["schemas_sha256"]
        )
        maxops = 6 if local else 50
        assert 0 <= r["operations"] <= min(maxops, 50 - b["used"]) and r[
            "turns"
        ] <= min(maxops, 50 - b["turns"])
        assert len(r["ops"]) == r["operations"] and (
            not local or all(not o["ok"] for o in r["ops"] if o["name"] == "search")
        )
        seen = set(b["seen"])
        replies = {}
        expected = []
        template = render_system_prompt(
            experience(MANUAL.read_text(encoding="utf8"), assets)
        )
        for dec in r["decisions"]:
            ident = dec["id"]
            versions = [
                i
                for i in (ident, ident + "-technical")
                if i in allrows
                and allrows[i]["status"] == "ok"
                and digest(read(FD / "http" / (i + ".response.json")))
                == dec["response"]
            ]
            assert len(versions) == 1
            key = versions[0]
            request = read(FD / "http" / (key + ".request.json"))
            ms = request["messages"]
            assert (
                ms[0]["content"] == template
                and ms[: len(b["wire"])][1:] == b["wire"][1:]
            )
            assert digest(ms) == dec["prefix"] and request["tools"] == schemas
            assert (
                request["model"] == "deepseek-flash"
                and request["thinking"] == {"type": "enabled"}
                and request["reasoning_effort"] == "low"
                and request["top_p"] == 0.95
            )
            menus += 1
            prefixes += 1
            for m in ms[len(b["wire"]) :]:
                if m["role"] == "tool":
                    assert (
                        m["tool_call_id"] in replies
                        and sha(m["content"].encode()) == replies[m["tool_call_id"]]
                    )
            material = read(FD / "http" / (key + ".response.json"))["choices"][0]
            calls = material["message"].get("tool_calls") or []
            op = [o for o in r["ops"] if o["turn"] == dec["turn"]]
            deny = [d["call"] for d in r["denials"] if d["turn"] == dec["turn"]]
            if material["finish_reason"] == "tool_calls" and calls:
                pending += 1
                assert [digest(t["id"]) for t in calls] == [
                    x["call_sha256"] for x in op
                ] + deny
            batch_seen = frozenset(seen)
            snapshot = digest(sorted(batch_seen))
            for o in op:
                rec = read(FD / "receipts" / (o["id"] + ".json"))
                rq = rec["request"]
                assert (
                    snapshot == rq["seen_sha256"]
                    and digest(rq["call_id"]) == o["call_sha256"]
                    and digest(rq["args"]) == o["args_sha256"]
                    and digest(rec) == o["receipt_sha256"]
                )
                if o["ok"] and o["name"] == "search":
                    seen.update(str(doc["docid"]) for doc in rec["docs"])
                    search += 1
                if o["ok"] and o["implementation"] == "generated":
                    assert (
                        digest(assets["tools"][o["name"]]["code"]) == rec["code_sha256"]
                    )
                if o["name"] == "read_document" and o["ok"]:
                    assert (o["implementation"] == "generated") == a.startswith("G-")
                assert all(
                    v["id"] in batch_seen
                    for v in rec.get("accesses", [])
                    if v["allowed"]
                )
                replies[rq["call_id"]] = o["visible_sha256"]
                checked_ops += 1
            if deny:
                from fd6_runner import BUDGET

                for t in calls:
                    if digest(t["id"]) in deny:
                        replies[t["id"]] = sha(BUDGET.encode())
            expected = (
                [t["id"] for t in calls]
                if material["finish_reason"] == "tool_calls"
                else []
            )
            if expected:
                nextid = r["run"] + f"-d{dec['turn'] + 1:02d}"
                nextid = nextid if nextid in allrows else r["run"] + "-close"
                if nextid in allrows:
                    nxt = read(FD / "http" / (nextid + ".request.json"))["messages"]
                    actual = [
                        m["tool_call_id"] for m in nxt[len(ms) :] if m["role"] == "tool"
                    ]
                    assert actual == expected
                    for m in nxt[len(ms) :]:
                        if m["role"] == "tool":
                            assert (
                                sha(m["content"].encode()) == replies[m["tool_call_id"]]
                            )
                    matched += len(expected)
                else:
                    assert r["status"] == "unknown"
        if r["final"]:
            finalid = (
                r["run"] + "-close"
                if r["status"] == "budget_final"
                else r["decisions"][-1]["id"]
            )
            assert any(
                read(FD / "http" / (i + ".response.json"))["choices"][0]["message"].get(
                    "content"
                )
                == r["final"]
                for i in (finalid, finalid + "-technical")
                if i in allrows and allrows[i]["status"] == "ok"
            )
    return {
        "runs": len(runs),
        "actor_request_prefixes": prefixes,
        "actual_menus": menus,
        "pending_tool_batches": pending,
        "matched_replies_in_next_actual_requests": matched,
        "validated_tool_receipts": checked_ops,
        "successful_formal_searches": search,
        "same_batch_seen_snapshot": True,
        "answer_sources": "ordinary visible content only",
        "historical_results_regraded": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {
        "baseline": baseline,
        "test": test,
        "archives": archives,
        "validation": validation,
    }
    parser.add_argument("action", choices=actions)
    actions[parser.parse_args().action]()
