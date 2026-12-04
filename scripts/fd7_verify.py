"""Verify each live charge, wire prefix, tool call and quoted observation against primary receipts."""

import json
from functools import lru_cache
from fd7_paths import FD, HIST, P, digest, read, sha
from fd7_setup import prior_hashes
from fd7_integrity import asset_for, isolation


def authenticated(partial=False):
    from fd3_run import CLOSE
    from fd4_tools import reader
    from fd5_wire import BUDGET
    from fd7_cases import begin, historical_boundary, sixth_boundary
    from fd7_control import band, money, rows
    from fd7_score import blocks
    from fd6_search import docs_from, visible_docs

    paths = sorted((FD / "runs").glob("*.json"))
    if partial:
        paths = [
            p for p in paths if (FD / "scoring" / (p.stem + ".verified.json")).is_file()
        ]
    rs = rows()
    by_id = {r["id"]: r for r in rs}
    assert len(by_id) == len(rs)
    for x in rs:
        req = FD / "http" / (x["id"] + ".request.json")
        res = FD / "http" / (x["id"] + ".response.json")
        assert sha(req.read_bytes()) == x["request_sha256"]
        if x["status"] in ("ok", "rejected"):
            assert sha(res.read_bytes()) == x["response_sha256"]
        if x["status"] == "ok":
            answer = read(res)
            assert answer["usage"] == x["usage"]
            assert (
                answer["model"] == read(FD / "system/format.json")["model"]
                and answer["system_fingerprint"]
                == read(FD / "system/format.json")["fingerprint"]
            )
            body = read(req)
            assert (
                body["max_tokens"] == 393216
                and body["thinking"] == {"type": "enabled"}
                and body["reasoning_effort"] == "low"
                and body["top_p"] == 0.95
            )
            u = x["usage"]
            ns = [
                u["prompt_cache_hit_tokens"],
                u["prompt_cache_miss_tokens"],
                u["completion_tokens"],
            ]
            assert sum(ns) == u["total_tokens"] and sum(ns[:2]) == u["prompt_tokens"]
            if x["cost_usd"] is not None:
                assert (
                    money(ns, "USD", band(x["start_utc"]))
                    == x["cost_usd"]
                    <= x["reserved"]["USD"]
                )
    for c in HIST:
        assert read(FD / "cases" / (c + ".boundary.json")) == (
            sixth_boundary(c) if c.startswith("N") else historical_boundary(c)
        )
    counts = {
        "calls": len(rs),
        "runs": 0,
        "ops": 0,
        "true_fixed_responses": 0,
        "nonempty_generated_spans": 0,
        "source_accesses": 0,
        "witnesses": 0,
        "normal_finals": 0,
    }

    @lru_cache(maxsize=24)
    def source(d):
        return reader()[0].get(d)

    @lru_cache(maxsize=500)
    def source_hash(d):
        return sha(source(d).encode())

    def message(ident):
        for logical in (ident + "-technical", ident):
            if logical in by_id and by_id[logical]["status"] == "ok":
                return read(FD / "http" / (logical + ".response.json"))["choices"][0][
                    "message"
                ]
        raise ValueError("Missing valid reply: " + ident)

    def req(ident):
        logical = ident + "-technical" if ident + "-technical" in by_id else ident
        return read(FD / "http" / (logical + ".request.json"))["messages"]

    for p in paths:
        r = read(p)
        k = r["run"]
        case = r["case"]
        b = begin(case)
        assert r["base_sha256"] == digest(b["wire"])
        assert r["prior_turns"] == b["turns"] and r["prior_operations"] == b["used"]
        assert r["turns"] + b["turns"] <= 50 and r["operations"] + b["used"] <= 50
        assert r["operations"] == len(r["ops"])
        out_ops = {}
        seen = set(b["seen"])
        turn_seen = set(seen)
        last = None
        for i, op in enumerate(r["ops"], b["used"] + 1):
            rec = read(FD / "receipts" / (op["id"] + ".json"))
            key = rec["request"]["call_id"]
            assert (
                op["step"] == i
                and op == read(FD / "ops" / (op["id"] + ".json"))
                and digest(rec) == op["receipt_sha256"]
            )
            assert (
                sha(rec["text"].encode()) == op["visible_sha256"]
                and digest(key) == op["call_sha256"]
            )
            assert (op["turn"], key) not in out_ops
            out_ops[op["turn"], key] = rec
            if op["turn"] != last:
                turn_seen = set(seen)
                last = op["turn"]
            assert rec["request"]["seen_sha256"] == digest(sorted(turn_seen))
            for access in rec.get("accesses", []):
                assert access["allowed"] == (access["id"] in turn_seen)
                if access["allowed"]:
                    assert source_hash(access["id"]) == access["source_sha256"]
                counts["source_accesses"] += 1
            for span in rec.get("ranges", []):
                d = span["doc"]
                lo, hi = span["chars"]
                assert (
                    d in turn_seen and sha(source(d)[lo:hi].encode()) == span["sha256"]
                )
                if (
                    op.get("implementation") == "generated"
                    or op["name"] != "read_document"
                ):
                    counts["nonempty_generated_spans"] += 1
            if op["name"] == "search" and rec["ok"]:
                assert (
                    rec["docs"] == docs_from(rec["blocks"]) == visible_docs(rec["text"])
                )
                seen.update(str(x["docid"]) for x in rec["docs"])
        prior = None
        last_msg = None
        for dec in r["decisions"]:
            ident = dec["id"]
            t = dec["turn"]
            if dec["fixed"]:
                assert (
                    t == b["turns"] + 1
                    and b["fixed"]
                    and digest(b["fixed"]) == dec["response"]
                    and ident not in by_id
                )
                m = b["fixed"]["choices"][0]["message"]
                w = b["wire"]
                counts["true_fixed_responses"] += 1
            else:
                w = req(ident)
                m = message(ident)
                assert digest(w) == dec["prefix"]
                if prior is None:
                    assert w[1:] == b["wire"][1:]
                else:
                    if (
                        prior[0] is None
                    ):  # fixed original reply with an arm-specific system
                        assert w[1 : len(prior)] == prior[1:]
                    else:
                        assert w[: len(prior)] == prior
                    assert all(x["role"] == "user" for x in w[len(prior) :])
            if dec["fixed"] and dec["prefix"] != digest(w):
                w = [None, *w[1:]]
            copied = {
                j: v
                for j, v in m.items()
                if j in ("role", "content", "tool_calls", "reasoning_content")
            }
            ids = [c["id"] for c in m.get("tool_calls", [])]
            assert len(set(ids)) == len(ids)
            prior = [*w, copied]
            for c in m.get("tool_calls", []):
                rec = out_ops.get((t, c["id"]))
                if rec:
                    assert rec["request"]["name"] == c["function"]["name"] and rec[
                        "request"
                    ]["args"] == json.loads(c["function"]["arguments"])
                    text = rec["text"]
                elif any(
                    z["turn"] == t and z["call"] == digest(c["id"])
                    for z in r["denials"]
                ):
                    text = BUDGET
                else:
                    continue
                prior.append({"role": "tool", "tool_call_id": c["id"], "content": text})
            last_msg = m
        if r["status"] == "budget_final":
            z = req(k + "-close")
            assert z[-1] == {"role": "user", "content": CLOSE} and (
                z[:-1] == prior or prior[0] is None and z[1:-1] == prior[1:]
            )
            last_msg = message(k + "-close")
        if r["final"]:
            assert last_msg and r["final"] == last_msg.get("content")
            assert not last_msg.get("tool_calls")
            counts["normal_finals"] += 1
        g = read(FD / "scoring" / (k + ".verified.json"))
        assert g["trajectory_sha256"] == digest(r)
        obs = {v["key"]: v for v in blocks(r)}
        for witness in g["witnesses"]:
            ob = obs[witness["key"]]
            lo, hi = witness["within"]
            assert (
                sha(ob["text"].encode()) == witness["observation_sha256"]
                and sha(ob["text"][lo:hi].encode()) == witness["quote_sha256"]
            )
            counts["witnesses"] += 1
        asset = asset_for(r)
        assert digest(asset) == r["assets_sha256"]
        for event in r["routes"]:
            assert event["code_sha256"] == digest(asset["workflow"]["code"])
        for op in r["ops"]:
            if op.get("implementation") == "generated" and op["ok"]:
                rec = read(FD / "receipts" / (op["id"] + ".json"))
                assert digest(asset["tools"][op["name"]]["code"]) == rec["code_sha256"]
        for dec in r["decisions"]:
            if not dec["fixed"]:
                d = dec["id"]
                reply = next(
                    read(FD / "http" / (k + ".response.json"))
                    for k in (d + "-technical", d)
                    if k in by_id and by_id[k]["status"] == "ok"
                )
                assert dec["response"] == digest(reply)
                k = d + "-technical" if d + "-technical" in by_id else d
                real = read(FD / "http" / (k + ".request.json"))
                from fd6_runner import schema_for

                assert real["tools"] == schema_for(
                    b["schemas"], "H" if r["arm"] == "HT" else r["arm"], asset
                )
        counts["runs"] += 1
        counts["ops"] += len(r["ops"])
    if not partial:
        assert counts["ops"] == len(list((FD / "ops").glob("*.json")))
    assert prior_hashes() == read(P / "prior.lock.json")
    return counts


def verify():
    from common import dump
    from fd7_control import rows
    from fd7_paths import R
    from fd7_replay import normal_ok

    from fd6_setup import resources
    from fd7_paths import VENDOR, SOURCE, MANUAL, BASE, ROOT
    import subprocess

    source_lock = read(P / "sources.lock.json")
    current = resources()
    assert all(current[k] == source_lock[k] for k in current)
    assert (
        sha(MANUAL.read_bytes()) == source_lock["manual_sha256"]
        and sha(SOURCE.read_bytes()) == source_lock["deployed_search_agent_sha256"]
    )
    assert (
        sha(
            subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(VENDOR),
                    "show",
                    "HEAD:src/search_ttl/agent/search_agent.py",
                ]
            )
        )
        == source_lock["upstream_agent_sha256"]
    )
    assert (
        subprocess.check_output(
            [
                "git",
                "diff",
                BASE,
                "--",
                "scripts/fd6*.py",
                "tests/test_fd6*.py",
                "reports/fd6",
                "protocol/fd6",
            ],
            cwd=ROOT,
        )
        == b""
    )
    recovery = (
        read(FD / "system/reader_startup_recovery.json")
        if (FD / "system/reader_startup_recovery.json").is_file()
        else None
    )
    if recovery:
        bills = {c["id"]: c for c in rows()}
        for ident, hashes in recovery["completed_paid_responses"].items():
            b = bills[ident]
            assert (
                b["status"] == "ok"
                and [b["request_sha256"], b["response_sha256"]] == hashes
                and ident + "-technical" not in bills
            )
    totals = authenticated()
    checks = isolation(rows())
    events = read(FD / "replays/calibration.json")
    original = [v for v in events if v["arm"] == "O"]
    reference = [v for v in events if v["arm"] == "HW"]
    for a, b in zip(original, reference):
        assert (
            a["id"] == b["id"]
            and a["provider_sha256"] == b["provider_sha256"]
            and a["prefix_sha256"] == b["prefix_sha256"]
        )
    protected = [
        v
        for v in original
        if v["partition"] != "synthetic" and v["id"] not in ("F04", "F05", "N02")
    ]
    assert len(protected) == 10 and all(normal_ok(v) for v in protected)
    source = [v for v in original if v["id"] in ("F04", "F05", "N02")]
    assert [v["pending"] for v in source] == [3, 2, 1] and all(
        not v["dispatcher"] and not v["visible_terminal"] for v in source
    )
    assert all(
        v["batch_complete"] for v in reference if v["id"] in ("F04", "F05", "N02")
    )
    data = {
        "wire_and_source": totals,
        "reader_startup_recovery": recovery,
        "isolation_and_freeze": checks,
        "real_normal_event_inputs": len(protected),
        "synthetic_inputs": sum(x["partition"] == "synthetic" for x in original),
        "same_response_human_reference_pass": 3,
        "original_stopped_early": 3,
        "sandbox": read(FD / "system/sandbox.json"),
        "format": read(FD / "system/format.json"),
        "retriever_calibration": read(FD / "system/ready.json"),
        "pinned_source_rehashed": {
            "files": len(current["resources"]),
            "bytes": current["total_bytes"],
            "upstream": source_lock["upstream_agent_sha256"],
            "deployed_agent": source_lock["deployed_search_agent_sha256"],
            "manual": source_lock["manual_sha256"],
        },
        "historical_digests_reverified": read(P / "prior.lock.json"),
        "independent_cases_frozen_before_calls": read(
            P / "sample_manifest.redacted.json"
        )["cases"],
        "public_manifest_verifier": "scripts/fd7_release.py",
    }
    dump(R / "engineering_checks.json", data)
    return data


if __name__ == "__main__":
    print(verify()["wire_and_source"])
