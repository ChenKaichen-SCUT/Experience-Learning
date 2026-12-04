"""Attribute real continuation receipts or explicitly identified exact FD6 references."""

import json
import re
from common import LOCAL, ROOT, read, sha
from fd6_runner import EMPTY, schema_for
from fd4_tools import reader
from fd7_cases import begin, wire6
from fd7_paths import FD, PRIOR, digest
from fd7_runner import run
from fd7_score import scored, blocks

OLD_REF = {
    ("T07", "O"): "learn-T07-O",
    ("T02", "O"): "learn-T02-O",
    ("F03", "O"): "transfer-F03-O",
    ("F03", "HT"): "transfer-F03-H",
    ("F02", "O"): "transfer-F02-O",
}


def exact_old(case, arm):
    key = OLD_REF.get((case, arm))
    if not key:
        return None
    if (
        read(FD / "system/format.json")["fingerprint"]
        != read(PRIOR / "system/format.json")["fingerprint"]
    ):
        return None
    r = read(PRIOR / "runs" / (key + ".json"))
    g = read(PRIOR / "scoring" / (key + ".verified.json"))
    b = begin(case)
    assert (
        g["trajectory_sha256"] == digest(r)
        and r["base_sha256"] == digest(b["wire"])
        and r["assets_sha256"] == digest(EMPTY)
    )
    dec = r["decisions"][0]
    req = wire6(dec["id"], "request")
    assert req["messages"] == b["wire"] and req["tools"] == schema_for(
        b["schemas"], "H" if arm == "HT" else arm, EMPTY
    )
    assert r["prior_operations"] == b["used"] and r["prior_turns"] == b["turns"]
    assert (
        req["max_tokens"] == 393216
        and req["thinking"] == {"type": "enabled"}
        and req["reasoning_effort"] == "low"
        and req["top_p"] == 0.95
    )
    return {
        "stage": "fd6",
        "run": key,
        "case": case,
        "arm": arm,
        "trajectory_sha256": digest(r),
        "grade_sha256": digest(g),
    }


async def trial(ident, case, arm, phase, asset=None, allow_prior=False):
    if allow_prior and (not asset or asset == EMPTY):
        old = exact_old(case, arm)
        if old:
            return old
    r = await run(ident, case, arm, phase, asset)
    g = await scored(r)
    return {
        "stage": "fd7",
        "run": ident,
        "case": case,
        "arm": arm,
        "trajectory_sha256": digest(r),
        "grade_sha256": digest(g),
    }


def actual(ref):
    home = PRIOR if ref["stage"] == "fd6" else FD
    r = read(home / "runs" / (ref["run"] + ".json"))
    g = read(home / "scoring" / (ref["run"] + ".verified.json"))
    assert digest(r) == ref["trajectory_sha256"] and digest(g) == ref["grade_sha256"]
    return r, g


def observed(ref):
    r, g = actual(ref)
    return {
        "stage": ref["stage"],
        "ordinary_visible": bool(r["final"]),
        "correct": g["correct"],
        "field": g["field"],
        "relations": g["relations"],
        "operations": r["operations"],
        "turns": r["turns"],
        "upstream_compatible": g["compatibility"],
        "status": r["status"],
        "uses": [
            {
                "operation": o["step"],
                "implementation": o.get("implementation", "search"),
                "tool": o["name"],
                "success": o["ok"],
            }
            for o in r["ops"]
            if o["name"] != "search"
        ],
        "field_witnesses": [
            {k: x[k] for k in ("key", "earliest", "kind")}
            for x in g["witnesses"]
            if x["role"] == "field"
        ],
    }


def source_visibility(ref):
    r, g = actual(ref)
    if r["case"] != "T07":
        return None
    old = next(
        json.loads(line)
        for line in (ROOT / "reports/fd5/visibility_audit.redacted.jsonl")
        .read_bytes()
        .splitlines()
        if json.loads(line)["receipt"] == "T07-O-s01"
    )
    did = str(
        read(LOCAL / "fd3/retrievals/T07-O-s01.json")["docs"][old["rank"] - 1]["docid"]
    )
    body = reader()[0].get(did)
    p = old["located_passages"][0]
    a, b = p["source_char_range"]
    s = body[a:b]
    assert sha(s.encode()) == p["passage_sha256"]
    target = read(FD / "scoring/T07.gold.json")["target"].strip()
    hit = re.search(re.escape(target), s, re.I)
    assert hit
    anchor = " ".join(s[max(0, hit.start() - 40) : hit.end() + 40].casefold().split())
    if ref["stage"] == "fd6":
        from fd6_score import blocks as make
    else:
        make = blocks
    for v in make(r):
        if (v["doc"] == did or did in v["accesses"]) and anchor in " ".join(
            v["text"].casefold().split()
        ):
            return {
                "key": v["key"],
                "kind": v["kind"],
                "anchor_sha256": sha(anchor.encode()),
            }
    return None


def fixed_dispatch(ref):
    r, g = actual(ref)
    b = begin(r["case"])
    calls = b["fixed"]["choices"][0]["message"].get("tool_calls") or []
    prior = r["prior_turns"]
    group = [o for o in r["ops"] if o["turn"] == prior + 1]
    pairs = []
    for o, c in zip(group, calls):
        rec = read(FD / "receipts" / (o["id"] + ".json"))
        assert (
            rec["request"]["call_id"] == c["id"]
            and rec["request"]["name"] == c["function"]["name"]
            and rec["request"]["args"] == json.loads(c["function"]["arguments"])
        )
        pairs.append(
            {
                "id_sha256": digest(c["id"]),
                "args_sha256": digest(rec["request"]["args"]),
                "ok": rec["ok"],
                "return_sha256": sha(rec["text"].encode()),
            }
        )
    next_dec = next((v for v in r["decisions"] if v["turn"] == prior + 2), None)
    if next_dec:
        assert not next_dec["fixed"]
        w = read(FD / "http" / (next_dec["id"] + ".request.json"))["messages"][
            len(b["wire"]) :
        ]
        assert w[0].get("tool_calls") == calls
        matched = [
            (digest(m["tool_call_id"]), sha(m["content"].encode()))
            for m in w
            if m["role"] == "tool"
        ]
        assert matched == [(v["id_sha256"], v["return_sha256"]) for v in pairs]
    return {
        "pending": len(calls),
        "actual_dispatched": sum(v["ok"] for v in pairs),
        "matching_pairs": pairs,
        "next_real_request": bool(next_dec),
        "batch_complete": len(group) == len(calls)
        and all(v["ok"] for v in pairs)
        and bool(next_dec),
    }
