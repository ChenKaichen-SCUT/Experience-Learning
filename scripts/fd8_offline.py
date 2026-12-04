"""FD8-0/1 native calls, equal-payload sensitivity and separate evaluator-side oracle."""

# ruff: noqa: UP031 -- reconstruct the exact historical tool formatting for hash comparison.

import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from common import jsonl, table
from fd4_tools import reader
from fd8_common import (
    AUX,
    FD,
    LOCAL,
    READERS,
    ROOT,
    P,
    R,
    array,
    digest,
    filehash,
    lock,
    norm,
    read,
    sha,
    tool,
)
from fd8_tools import blind_args, covers, cut_tokens, invoke, reader_lock, unbox


def examine_b(text, args, result, span):
    pattern = args.get("pattern")
    pattern = pattern.strip() if isinstance(pattern, str) else ""
    docid = str(args["docid"]).strip()
    limit = min(20000, max(500, int(args.get("max_chars") or 6000)))
    lines = text.splitlines()
    blocks = []
    hits = 0
    if pattern:
        rx = re.compile(pattern, re.IGNORECASE)
        for i, line in enumerate(lines):
            if rx.search(line):
                hits += 1
                b = "\n".join(lines[max(0, i - 1) : i + 2]).strip()
                if b and b not in blocks:
                    blocks.append(b)
        joined = "\n---\n".join(blocks)
        if blocks:
            expected = (
                "Matches in document %s:\n" % docid
                + joined[:limit]
                + ("\n...[truncated]" if len(joined) > limit else "")
            )
        else:
            expected = (
                "No line of document %s matched %r (document is %d characters). Try a shorter or simpler pattern, or omit the pattern to read the beginning of the document."
                % (docid, pattern, len(text))
            )
    else:
        joined = text
        expected = (
            "Document %s (%d characters):\n" % (docid, len(text))
            + text[:limit]
            + (
                "\n...[truncated; document is %d characters. Pass a 'pattern' to target a specific passage.]"
                % len(text)
                if len(text) > limit
                else ""
            )
        )
    assert expected == result
    return {
        "pattern_present": bool(pattern),
        "max_chars": limit,
        "matched_lines": hits,
        "lines": len(lines),
        "input_chars": len(text),
        "largest_line_chars": max(map(len, lines), default=0),
        "before_cut_chars": len(joined),
        "span_in_joined_at": joined.casefold().find(span.casefold()) if span else None,
        "span_in_return": norm(span) in norm(result) if span else None,
        "truncated": len(joined) > limit,
        "intermediate_reconstructs_native": True,
    }


def replay():
    corpus, _ = reader()
    w = read(FD / "reviewer/witnesses.json")
    out = []
    for z in array(ROOT / "reports/fd7/historical_field_visibility.redacted.jsonl"):
        c = z["case"]
        rid = z["run"]
        if c not in ("F03", "N01", "T07") or not z["source_reads"]:
            continue
        arm = "H" if z["arm"] in ("H", "HT") else "G-" + z["arm"]
        home = LOCAL / z["stage"]
        run = read(home / "runs" / (rid + ".json"))
        seen = set(read(FD / "cases" / (c + ".boundary.json"))["seen"])
        last = None
        snapshot = None
        for op in run["ops"]:
            rec = read(home / "receipts" / (op["id"] + ".json"))
            if last != op["turn"]:
                snapshot = frozenset(seen)
                last = op["turn"]
            assert op["visible_sha256"] == sha(rec["text"].encode()) and rec["request"][
                "seen_sha256"
            ] == digest(sorted(snapshot))
            if op["name"] == "search":
                if rec["ok"]:
                    seen.update(str(d["docid"]) for d in rec["docs"])
                continue
            args = rec["request"]["args"]
            did = args.get("docid")
            if digest(did) != z["source_doc_sha256"]:
                continue
            if arm != "H":
                assert rec["code_sha256"] == digest(tool(arm)[0])
            actual = invoke("hist-" + op["id"], arm, args, snapshot, corpus.get)
            assert actual["text"] == rec["text"] and actual.get(
                "ranges", []
            ) == rec.get("ranges", [])
            field = next(
                v["text"]
                for d in w[c]
                if d["doc"] == did
                for v in d["spans"]
                if v["role"] == "field"
            )
            out.append(
                {
                    "case": c,
                    "arm": arm,
                    "stage": z["stage"],
                    "historical_run": rid,
                    "id": op["id"],
                    "call_id_sha256": op["call_sha256"],
                    "args_sha256": digest(args),
                    "doc_sha256": digest(did),
                    "seen_sha256": digest(sorted(snapshot)),
                    "historical_and_observed_sha256": sha(actual["text"].encode()),
                    "bytes": len(actual["text"].encode()),
                    "field": covers(actual["text"], field),
                    "old_correct": z["ordinary_correct"],
                    "seconds": actual["elapsed"],
                    "trace": examine_b(
                        corpus.get(did), args, unbox(actual["text"]), field
                    )
                    if arm == "G-B"
                    else None,
                }
            )
    assert sum(x["case"] == "F03" and x["arm"] == "G-B" for x in out) == 6
    jsonl(R / "offline_replay.jsonl", out)
    return out


def native(c, doc, arm, condition, terms, source, seen):
    _, tok = reader()
    out = []
    hist = []
    did = doc["doc"]
    spans = [z for z in doc["spans"] if z["role"] == "field"]
    for n in range(1, 5 if condition in ("L1", "chunks") else 2):
        if condition == "max_blind":
            args = {"docid": did, "pattern": re.escape(terms[0]), "max_chars": 20000}
        elif condition == "oracle":
            if not spans:
                break
            s = spans[0]
            a, b = s["chars"]
            if arm == "H":
                # Pages may back off a Unicode boundary. Locate the exact page through the reference tokenizer.
                from fd4_tools import page_of

                with reader_lock:
                    page = 0
                    while True:
                        _, more, ab, _, _ = page_of(source, tok, page)
                        if a < ab[1] or not more:
                            break
                        page += 1
                args = {"docid": did, "page": page}
            elif arm == "G-R":
                args = {"docid": did, "start": max(0, a - 60), "length": b - a + 120}
            elif arm == "G-B":
                args = {
                    "docid": did,
                    "pattern": re.escape(s["text"].strip()[:55]),
                    "max_chars": 20000,
                }
            else:
                args = {
                    "docid": did,
                    "terms": [s["text"].strip()[:55]],
                    "window": 1000,
                    "max_matches": 100,
                    "include_percent_contexts": False,
                }
        else:
            args = blind_args(arm, did, terms, hist, chunks=condition == "chunks")
        if args is None:
            break
        ident = f"{doc['instance']}-{arm}-{condition}-{n}"
        private = FD / "offline" / (ident + ".json")
        if private.exists():
            rec = read(private)
            assert rec["args"] == args and rec["seen_sha256"] == digest(sorted(seen))
        else:
            rec = invoke(
                ident, arm, args, seen, lambda key: source if key == did else None
            )
            rec.update(args=args, seen_sha256=digest(sorted(seen)))
            lock(private, rec)
        hist.append(rec)
        text = rec["text"]
        v = unbox(text)
        with reader_lock:
            cap4, tokens = cut_tokens(text, 4096, tok)
            cap1, _ = cut_tokens(text, 1024, tok)

        def matched(t, serialized=False):
            return [
                s["sha256"]
                for s in spans
                if covers(t, s["text"], serialized=serialized)
            ]

        trunc = "[truncated" in text.lower() or (
            isinstance(v, dict)
            and any(
                v.get(k) is True
                for k in (
                    "truncated",
                    "truncated_matches",
                    "truncated_percent_contexts",
                )
            )
        )
        err = (
            not rec["ok"]
            or isinstance(v, dict)
            and "error" in v
            or isinstance(v, str)
            and v.startswith("ERROR:")
        )
        row = {
            "case": c,
            "instance": doc["instance"],
            "arm": arm,
            "condition": condition,
            "attempt": n,
            "id": ident,
            "doc_sha256": digest(did),
            "args_sha256": digest(args),
            "arg_keys": sorted(args),
            "wire_sha256": sha(text.encode()),
            "host_ok": rec["ok"],
            "semantic_error": bool(err),
            "internal_truncation": trunc,
            "l2_cut4096": text != cap4,
            "l2_cut1024": text != cap1,
            "no_match": isinstance(v, str)
            and v.startswith("No line of document ")
            or isinstance(v, dict)
            and isinstance(v.get("matches"), list)
            and not v["matches"],
            "repeat_wire": any(p["text"] == text for p in hist[:-1]),
            "bytes": len(text.encode()),
            "tokens": tokens,
            "seconds": rec["elapsed"],
            "field_spans": matched(text),
            "field_spans_4096": matched(cap4, True),
            "field_spans_1024": matched(cap1, True),
            "observed_percent_contexts": len(v.get("percent_contexts", []))
            if isinstance(v, dict)
            else 0,
        }
        if arm == "G-B" and spans and not err:
            row["b_intermediate"] = examine_b(source, args, v, spans[0]["text"])
        out.append(row)
    return out


def offline():
    if (R / "offline_seal.json").exists():
        return
    if not (P / "plan.json").is_file():
        raise RuntimeError("Freeze must precede offline execution")
    corpus, _ = reader()
    wit = read(FD / "reviewer/witnesses.json")
    reps = replay()
    allrows = []
    for c, docs in wit.items():
        terms = [t["value"] for t in read(FD / "blind" / (c + ".json"))["terms"]]
        seen = frozenset(read(FD / "cases" / (c + ".boundary.json"))["seen"])
        for d in docs:
            if not d["included"]:
                continue
            source = corpus.get(d["doc"])
            assert sha(source.encode()) == d["source_sha256"]
            jobs = [(a, "L1") for a in (*READERS, *AUX)] + [("G-R", "chunks")]
            if d["spans"]:
                jobs.extend((a, "oracle") for a in READERS)
                if c in ("F03", "N01", "T07"):
                    jobs.append(("G-B", "max_blind"))
            with ThreadPoolExecutor(3) as pool:

                def execute_job(j, c=c, d=d, terms=terms, source=source, seen=seen):
                    return native(c, d, *j, terms, source, seen)

                for rows in pool.map(execute_job, jobs):
                    allrows.extend(rows)
        print("Offline", c, len(allrows), flush=True)
    jsonl(R / "offline_calls.redacted.jsonl", allrows)
    paired = []
    main = {}
    for c, docs in wit.items():
        primary = docs[0]
        main[c] = primary["kind"]
        for arm in (*READERS, *AUX):
            rows = [
                r
                for r in allrows
                if r["case"] == c
                and r["instance"] == primary["instance"]
                and r["arm"] == arm
                and r["condition"] == "L1"
            ]
            p = {
                "case": c,
                "arm": arm,
                "kind": main[c],
                "calls": len(rows),
                "tokens": sum(x["tokens"] for x in rows),
                "bytes": sum(x["bytes"] for x in rows),
                "errors": sum(x["semantic_error"] for x in rows),
                "truncations": sum(x["internal_truncation"] for x in rows),
                "identical_wires": sum(x["repeat_wire"] for x in rows),
            }
            for cutoff in (1, 2, 4):
                for suffix in ("", "_4096", "_1024"):
                    required = {
                        s["sha256"] for s in primary["spans"] if s["role"] == "field"
                    }
                    hits = set().union(
                        *(set(x["field_spans" + suffix]) for x in rows[:cutoff])
                    )
                    p["hit" + str(cutoff) + suffix] = (
                        required <= hits if required else None
                    )
            paired.append(p)
    table(R / "offline_pairs.csv", list(paired[0]), paired)
    hidden = [c for c, k in main.items() if c != "T07" and k == "hidden_required"]
    counts = {
        a: {
            key: sum(
                bool(row[key])
                for row in paired
                if row["arm"] == a and row["case"] in hidden
            )
            for key in ("hit1", "hit2", "hit4", "hit4_4096", "hit4_1024")
        }
        for a in (*READERS, *AUX)
    }
    summary = {
        "questions": len(wit),
        "instances": sum(d["included"] for ds in wit.values() for d in ds),
        "original_docs_reviewed": sum(map(len, wit.values())),
        "main_distribution": dict(Counter(main.values())),
        "non_source_hidden_questions": hidden,
        "covered": counts,
        "original_replayed": len(reps),
        "native_calls": len(allrows),
        "new_model_requests": 0,
    }
    lock(R / "offline_summary.json", summary)
    breakdown = [
        {
            "arm": a,
            "condition": k,
            "calls": len(l),
            "semantic_errors": sum(v["semantic_error"] for v in l),
            "no_match": sum(bool(v["no_match"]) for v in l),
            "internal_truncations": sum(v["internal_truncation"] for v in l),
            "same_wire": sum(v["repeat_wire"] for v in l),
            "tokens": sum(v["tokens"] for v in l),
        }
        for a in (*READERS, *AUX)
        for k in ("L1", "oracle", "max_blind", "chunks")
        if (l := [r for r in allrows if r["arm"] == a and r["condition"] == k])
    ]
    table(R / "failure_breakdown.csv", list(breakdown[0]), breakdown)
    lock(
        R / "offline_seal.json",
        {
            p: filehash(R / p)
            for p in (
                "offline_replay.jsonl",
                "offline_calls.redacted.jsonl",
                "offline_pairs.csv",
                "offline_summary.json",
                "failure_breakdown.csv",
            )
        },
    )
