"""Supplement the preregistered primary boundaries with each arm's own archived observations."""

import json
import re
import sqlite3

from common import jsonl
from fd5_retrieve import visible_docs
from fd8_common import FD, LOCAL, ROOT, R, array, digest, filehash, read, sha


def run_inventory():
    sources = read(FD / "blind/sources.json")
    out = []
    for s in (2, 3, 4, 5, 6, 7):
        home = LOCAL / f"fd{s}"
        db = home / ("system/ledger.sqlite" if s >= 6 else "ledger/attempts.sqlite")
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as con:
            indexed = [
                json.loads(r[0])
                for r in con.execute(
                    "select value from " + ("records" if s >= 6 else "attempts")
                )
            ]
        for p in sorted(
            (home / "runs").glob("*.json" if s >= 6 else "*.trajectory.json")
        ):
            v = read(p)
            rid = v.get("run", v.get("rid"))
            c = v.get("case")
            if not rid or not c:
                continue
            key = "F04" if c == "F04F" else c
            if key not in sources:
                continue
            items = [
                r
                for r in indexed
                if r.get("kind")
                in ("actor", "terminal", "decision", "model", "close", "budget_final")
                and (
                    r.get("run") == rid
                    or re.fullmatch(
                        re.escape(rid) + r"-(?:[td]\d+|close)(?:-technical)?", r["id"]
                    )
                )
            ]
            if not items:
                items = [
                    r
                    for r in indexed
                    if re.fullmatch(
                        re.escape(rid) + r"-(?:[td]\d+|close)(?:-technical)?", r["id"]
                    )
                ]
            docs = set()
            windows = set()
            first = None
            requests = 0

            def scan(text, docs=docs, windows=windows):
                if not isinstance(text, str) or not text.lstrip().startswith(
                    ("[", "{")
                ):
                    return
                try:
                    ds = visible_docs(text)
                except (AttributeError, KeyError, ValueError, TypeError):
                    return
                for d in ds:
                    if not isinstance(d, dict) or not all(
                        k in d for k in ("docid", "snippet", "score")
                    ):
                        continue
                    docs.add(str(d["docid"]))
                    windows.add((str(d["docid"]), sha(d["snippet"].encode())))

            for r in items:
                f = home / "http" / (r["id"] + ".request.json")
                if not f.is_file():
                    continue
                assert filehash(f) == r["request_sha256"]
                requests += 1
                for m in read(f)["messages"]:
                    if m["role"] == "tool":
                        scan(m["content"])
                if first is None:
                    first = len(docs)
            for f in sorted(
                (home / ("receipts" if s >= 6 else "retrievals")).glob(rid + "-*.json")
            ):
                rec = read(f)
                if rec.get("docs"):
                    scan(rec.get("text", rec.get("tool_str")))
            g = (
                home
                / "scoring"
                / (rid + (".verified.json" if s >= 6 else ".judgment.json"))
            )
            out.append(
                {
                    "case": key,
                    "qid_sha256": sources[key]["qid_sha256"],
                    "stage": f"fd{s}",
                    "run": rid,
                    "stage_arm": v["arm"],
                    "authenticated_request_files": requests,
                    "docs_in_first_observed_request": first,
                    "visible_source_count": len(docs),
                    "visible_document_set_sha256": digest(sorted(docs)),
                    "distinct_window_count": len(windows),
                    "window_set_sha256": digest(sorted(windows)),
                    "status": v.get("status"),
                    "historical_grade": read(g).get("correct") if g.exists() else None,
                    "original_asset_sha256": v.get("assets_sha256"),
                    "run_file_sha256": filehash(p),
                    "fixed_response_or_unpaid_prefix_only": requests == 0,
                }
            )
    jsonl(R / "historical_runs.redacted.jsonl", out)
    return {
        "observed_runs": len(out),
        "by_stage": {
            s: sum(x["stage"] == s for x in out)
            for s in sorted({x["stage"] for x in out})
        },
        "distinct_question_ids": len({x["qid_sha256"] for x in out}),
        "fd1_external_separate": {
            "trajectories": len(array(ROOT / "reports/fd1/cases.redacted.jsonl")),
            "independent_questions": len(
                {v["case"] for v in array(ROOT / "reports/fd1/cases.redacted.jsonl")}
            ),
            "source": "reports/fd1/cases.redacted.jsonl",
            "included_in_FINDER_denominator": False,
        },
    }
