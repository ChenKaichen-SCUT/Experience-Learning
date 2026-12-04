"""Verify evidence against content leaves and their actual serialized byte-prefix positions."""

import json
import re
from collections import Counter

from fd4_tools import reader
from fd8_common import FD, R, array, lock, read, sha
from fd8_tools import cut_tokens


def leaves(text):
    decoder = json.JSONDecoder()

    def walk(i, path):
        while text[i].isspace():
            i += 1
        if text[i] in "{[":
            obj = text[i] == "{"
            i += 1
            n = 0
            while True:
                while text[i].isspace() or text[i] == ",":
                    i += 1
                if text[i] in "}]":
                    return i + 1
                if obj:
                    key, i = decoder.raw_decode(text, i)
                    while text[i].isspace() or text[i] == ":":
                        i += 1
                else:
                    key = n
                    n += 1
                i = yield from walk(i, (*path, key))
        val, end = decoder.raw_decode(text, i)
        if isinstance(val, str):
            yield path, i, val
        return end

    yield from walk(0, ())


def exposure(arm, wire, quote):
    rx = re.compile(r"\s+".join(re.escape(s) for s in quote.split()), re.IGNORECASE)
    ends = []
    for path, i, text in leaves(wire):
        eligible = (
            path[-1] in ("text", "context", "head")
            or "passages" in path
            or arm in ("G-R", "G-B")
            and path == ("result",)
        )
        if not eligible:
            continue
        lo = 0
        if arm == "G-B":
            if (
                not text.startswith(("Document ", "Matches in document "))
                or "\n" not in text
            ):
                continue
            lo = text.index("\n") + 1
        for m in rx.finditer(text, lo):
            pref = json.dumps(text[: m.end()], ensure_ascii=False)[:-1]
            assert wire.startswith(pref, i)
            ends.append(i + len(pref))
    return min(ends) if ends else None


def audit():
    corpus, tok = reader()
    rows = array(R / "offline_calls.redacted.jsonl")
    w = read(FD / "reviewer/witnesses.json")
    docs = {d["instance"]: d for v in w.values() for d in v}
    checks = Counter()
    differences = []
    for r in rows:
        d = docs[r["instance"]]
        spans = [s for s in d["spans"] if s["role"] == "field"]
        rec = read(FD / "offline" / (r["id"] + ".json"))
        wire = rec["text"]
        assert sha(wire.encode()) == r["wire_sha256"]
        for s in spans:
            a, b = s["chars"]
            assert corpus.get(d["doc"])[a:b] == s["text"]
            pos = exposure(r["arm"], wire, s["text"])
            for cap, name in [
                (None, "field_spans"),
                (4096, "field_spans_4096"),
                (1024, "field_spans_1024"),
            ]:
                n = (
                    len(wire)
                    if cap is None or r["tokens"] <= cap
                    else len(cut_tokens(wire, cap, tok)[0])
                )
                matched = pos is not None and pos <= n
                checks[name] += 1
                if matched != (s["sha256"] in r[name]):
                    differences.append(
                        {
                            "id": r["id"],
                            "arm": r["arm"],
                            "condition": r["condition"],
                            "field": s["sha256"],
                            "metric": name,
                            "authenticated": matched,
                        }
                    )
    return lock(
        R / "source_content_audit.json",
        {
            "return_hashes_checked": len(rows),
            "field_content_and_wire_position_checks": dict(checks),
            "disagreements": differences,
            "excluded_metadata": [
                "echoed terms and queries",
                "docid",
                "offsets",
                "lengths",
                "formatted headers",
                "error feedback",
            ],
        },
    )


def natural_evidence(runs):
    from fd8_common import digest, norm
    from fd8_compare import observations

    corpus, _ = reader()
    counts = Counter()
    issues = []
    for run in runs:
        rid = run["run"]
        graded = read(FD / "scoring" / (rid + ".verified.json"))
        obs = {b["key"]: b for b in observations(run)}
        steps = {op["step"]: op for op in run["ops"]}
        for w in graded["witnesses"]:
            b = obs[w["key"]]
            i, j = w["within"]
            q = b["text"][i:j]
            assert sha(q.encode()) == w["quote_sha256"]
            did = next(
                x
                for x in [b["doc"], *b["accesses"]]
                if x is not None and digest(str(x)) == w["doc_sha256"]
            )
            lo, hi = w["source_chars"]
            assert norm(corpus.get(did)[lo:hi]) == norm(q)
            counts[w["role"]] += 1
            if b["kind"] == "search":
                counts["source_window"] += 1
                continue
            key = re.match(r"^u(\d+)", b["key"])
            if not key:
                raise ValueError("Unexpected non-search prefix: " + rid)
            rec = read(FD / "receipts" / (steps[int(key[1])]["id"] + ".json"))
            counts["read_content_checks"] += 1
            if exposure(run["arm"], rec["text"], q) is None:
                issues.append(
                    {
                        "run": rid,
                        "key": b["key"],
                        "quote_sha256": w["quote_sha256"],
                        "role": w["role"],
                    }
                )
    return {"checks": dict(counts), "source_content_disagreements": issues}


if __name__ == "__main__":
    print(audit())
