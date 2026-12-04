"""After evaluation, look for specific independently authenticated field passages in actual tool outputs."""

import json
import re
from common import jsonl
from fd4_tools import reader
from fd6_score import blocks as prior_blocks
from fd7_paths import FD, LOCAL, PRIOR, R, read, digest, sha
from fd7_score import blocks
from fd7_study import actual


def anchors():
    old = [
        json.loads(line)
        for line in (R.parent / "fd5/visibility_audit.redacted.jsonl")
        .read_bytes()
        .splitlines()
    ]
    out = {}
    for c, st, name in (
        ("F03", "fd5", "F03-A-u01"),
        ("F02", "fd5", "F02-C-u02"),
        ("T07", "fd3", "T07-O-s01"),
        ("T02", "fd3", "T02-O-s02"),
    ):
        rec = next(r for r in old if r["receipt"] == name)
        did = str(
            read(LOCAL / st / "retrievals" / (name + ".json"))["docs"][rec["rank"] - 1][
                "docid"
            ]
        )
        z = rec["located_passages"][0]
        a, b = z["source_char_range"]
        body = reader()[0].get(did)
        value = body[a:b]
        assert sha(value.encode()) == z["passage_sha256"]
        m = re.search(
            re.escape(read(FD / "scoring" / (c + ".gold.json"))["target"].strip()),
            value,
            re.I,
        )
        anchor = value[max(0, m.start() - 40) : m.end() + 40] if m else value
        out[c] = [
            (
                digest(did),
                anchor,
                {
                    "reference": "FD5 authenticated passage",
                    "source_token": z["start_source_token"],
                    "field_verbatim": bool(m),
                },
            )
        ]
    # The N01 boundary was selected from a specific article identified by the previously supported B run.
    ident = "new-N01-B"
    r = read(PRIOR / "runs" / (ident + ".json"))
    g = read(PRIOR / "scoring" / (ident + ".verified.json"))
    assert (
        g["trajectory_sha256"] == digest(r)
        and g["correct"]
        and g["field"] == "supported"
    )
    oldblocks = {x["key"]: x for x in prior_blocks(r)}
    out["N01"] = []
    for w in g["witnesses"]:
        if w["role"] != "field":
            continue
        a, b = w["within"]
        o = oldblocks[w["key"]]
        q = o["text"][a:b]
        assert sha(q.encode()) == w["quote_sha256"]
        out["N01"].append(
            (
                w["doc_sha256"],
                q,
                {
                    "reference": "FD6 confirmed ordinary field witness",
                    "source_token": None,
                    "field_verbatim": True,
                },
            )
        )
    assert out["N01"]
    return out


def audit():
    assert (FD / "system/first_answers.json").is_file()
    wanted = anchors()
    refs = {}
    for p in (FD / "frozen").glob("transfer-*.json"):
        z = read(p)
        if z["actual"] and z["case"] in wanted:
            refs[z["actual"]["run"]] = z["actual"]
    for p in (FD / "learning").glob("*.tests.json"):
        t = read(p)
        for k in ("source_ref", "protection_ref"):
            if t.get(k):
                refs[t[k]["run"]] = t[k]
    for c in ("T07", "T02"):
        ref = read(FD / "frozen" / ("baseline-" + c + ".json"))
        refs[ref["run"]] = ref

    def norm(s):
        return " ".join(s.casefold().split())

    rows = []
    for ref in refs.values():
        r, g = actual(ref)
        c = r["case"]
        obs = (prior_blocks if ref["stage"] == "fd6" else blocks)(r)
        for doc, q, meta in wanted[c]:
            match = next(
                (
                    o
                    for o in obs
                    if (
                        digest(o["doc"]) == doc
                        or any(digest(d) == doc for d in o["accesses"])
                    )
                    and norm(q) in norm(o["text"])
                ),
                None,
            )
            key = match["key"] if match else None
            reads = []
            home = PRIOR if ref["stage"] == "fd6" else FD
            for op in r["ops"]:
                if op["name"] == "search":
                    continue
                rec = read(home / "receipts" / (op["id"] + ".json"))
                args = rec["request"]["args"]
                granted = any(
                    a["allowed"] and digest(a["id"]) == doc
                    for a in rec.get("accesses", [])
                )
                if not granted and digest(args.get("docid")) != doc:
                    continue
                if not rec["ok"]:
                    continue
                value = json.loads(rec["text"])
                result = value.get("result", value.get("text"))
                text = (
                    result
                    if isinstance(result, str)
                    else json.dumps(result, ensure_ascii=False)
                )
                focus = [
                    z["chars"] for z in rec.get("ranges", []) if digest(z["doc"]) == doc
                ]
                reads.append(
                    {
                        "step": op["step"],
                        "kind": op["name"],
                        "arg_keys": sorted(args),
                        "result_bytes": len(text.encode()),
                        "result_sha256": sha(text.encode()),
                        "visible_truncation_marker": "[truncated" in text.casefold(),
                        "visible_no_matching_line": text.startswith(
                            "No line of document "
                        ),
                        "field_span_in_return": any(
                            norm(q) in norm(v["text"])
                            for v in obs
                            if re.match(
                                r"^u" + str(op["step"]) + r"(?:$|[-.])", v["key"]
                            )
                        ),
                        "largest_authenticated_end_char": max(
                            (ab[1] for ab in focus), default=None
                        ),
                    }
                )
            rows.append(
                {
                    **meta,
                    "run": ref["run"],
                    "stage": ref["stage"],
                    "arm": ref["arm"],
                    "case": c,
                    "source_doc_sha256": doc,
                    "span_sha256": sha(q.encode()),
                    "first_actual_span": key,
                    "source_reads": reads,
                    "first_kind": match["kind"] if match else None,
                    "already_in_prefix": key.startswith("p") if key else None,
                    "new_exposure": bool(key and key.startswith("u")),
                    "ordinary_correct": g["correct"],
                    "verified_field": g["field"],
                    "relations": g["relations"],
                }
            )
    jsonl(R / "historical_field_visibility.redacted.jsonl", rows)
    return rows
