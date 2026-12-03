"""Project only QA/ID fields, screen by final answers, then extract selected timelines."""

import argparse
import ast
import importlib.util
import io
import json
import re
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pyarrow.parquet as pq
from common import BCP_REV, CODE, LOCAL, dump, read, sha
from download_public import BCP_REPO, ProjectedFile, fetch
from fd1_sources import BASE, MODELS, PLAN, PRIVATE, RUNS, scan_ids, verified_splits

VENDOR = CODE / "third_party/BrowseComp-Plus/scripts_build_index"
_spec = importlib.util.spec_from_file_location(
    "official_bcp_decrypt", VENDOR / "download_and_decrypt_run.py"
)
_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helper)
_definition = ast.parse((VENDOR / "decrypt_dataset.py").read_text(encoding="utf-8"))
_CANARY = next(
    ast.literal_eval(n.value)
    for n in _definition.body
    if isinstance(n, ast.Assign)
    and any(isinstance(t, ast.Name) and t.id == "DEFAULT_CANARY" for t in n.targets)
)


def decrypt(value):
    return _helper.decrypt_string(value, _CANARY)


def get_columns(entry):
    size = entry["file_bytes"]
    url = f"{BASE}/datasets/{BCP_REPO}/resolve/{BCP_REV}/{entry['path']}"
    receipts = []

    def take(a, b):
        if not 0 < b - a <= 2_000_000:
            raise ValueError("Unexpected size for projected QA fields")
        data = fetch(url + f"?fd1range={a}-{b - 1}", b - a, region=(a, b, size))
        receipts.append({"offset": a, "bytes": b - a, "sha256": sha(data)})
        return data

    tail = take(size - 8, size)
    offset = size - 8 - int.from_bytes(tail[:4], "little")
    footer = take(offset, size - 8)
    meta = pq.read_metadata(io.BytesIO(b"PAR1" + footer + tail))
    parts = [(0, b"PAR1"), (offset, footer + tail)]
    names = [
        "query_id",
        "query",
        "answer",
        "gold_docs.list.element.docid",
        "evidence_docs.list.element.docid",
    ]
    for i in range(meta.num_row_groups):
        g = meta.row_group(i)
        for j in range(g.num_columns):
            col = g.column(j)
            if col.path_in_schema not in names:
                continue
            start = col.dictionary_page_offset if col.has_dictionary_page else col.data_page_offset
            parts.append((start, take(start, start + col.total_compressed_size)))
    rows = pq.ParquetFile(ProjectedFile(size, parts)).read(columns=names).to_pylist()
    return rows, {"path": entry["path"], "ranges": receipts}


def questions():
    wanted = set(scan_ids())
    result = {}
    receipts = []
    with ThreadPoolExecutor(4) as pool:
        for rows, receipt in pool.map(get_columns, read(LOCAL / "id_receipts.json")):
            for row in rows:
                if row["query_id"] in wanted:
                    result[row["query_id"]] = row
            receipts.append(receipt)
    if set(result) != wanted:
        raise ValueError("Missing validation metadata")
    dump(PRIVATE / "projected_encrypted.json", result)
    dump(PRIVATE / "projection_receipts.json", receipts)


def normalized(s):
    s = unicodedata.normalize("NFKC", s).casefold()
    return " ".join(re.findall(r"[^\W_]+", s, re.UNICODE))


def extract_answer(final):
    if not isinstance(final, str):
        return None
    text = final.replace("**", "").replace("__", "")
    hits = list(
        re.finditer(r"(?im)^[ \t]*(?:[-#*>\s]{0,8})?(?:exact|final)\s+answer\s*[:：]\s*", text)
    )
    if not hits:
        return None
    tail = re.split(r"(?im)^\s*[-#*>\s]{0,8}confidence\s*[:：]", text[hits[-1].end() :])[0].strip()
    tail = re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", "", tail).strip()
    return tail or None


def auto_score(target, candidate):
    if not candidate:
        return "unknown", "no_unambiguous_answer_field"
    a, b = normalized(target), normalized(candidate)
    if a and a == b:
        return "correct", "normalized_exact"
    if re.fullmatch(
        r"(?:unknown|not found|unable to determine|cannot determine|insufficient information|i don t know|none|unable to verify|undetermined|not determined|unable to identify)",
        b,
    ):
        return "incorrect", "explicit_abstention"
    if re.fullmatch(r"\d+", a) and re.fullmatch(r"\d+", b) and int(a) != int(b):
        return "incorrect", "conflicting_single_integers"
    return "unknown", "semantic_review_needed"


def screened():
    ids = scan_ids()
    data = read(PRIVATE / "projected_encrypted.json")
    records = {q: {} for q in ids}
    counts = {}
    for model in MODELS:
        total = 0
        seen = set()
        with (RUNS / (model + ".jsonl")).open("rb") as f:
            for line_no, line in enumerate(f, 1):
                row = json.loads(line)
                total += 1
                q = str(row["query_id"])
                if q in seen:
                    raise ValueError("Duplicate question in a run")
                seen.add(q)
                if q not in records:
                    continue
                events = row["result"]
                finals = [(i, e) for i, e in enumerate(events) if e["type"] == "output_text"]
                accepted = (
                    len(finals) == 1
                    and finals[0][0] == len(events) - 1
                    and row["status"] == "completed"
                )
                final = (
                    decrypt(finals[0][1]["output"])
                    if accepted and isinstance(finals[0][1]["output"], str)
                    else None
                )
                answer = extract_answer(final)
                target = decrypt(data[q]["answer"])
                grade, basis = auto_score(target, answer)
                records[q][model] = {
                    "line": line_no,
                    "line_sha256": sha(line),
                    "outcome": grade,
                    "basis": basis,
                    "answer": answer,
                    "target": target,
                    "final": final,
                    "status": row["status"],
                    "final_event": finals[-1][0] if finals else None,
                }
        counts[model] = {
            "rows": total,
            "unique": len(seen),
            "validation_available": len(seen & set(verified_splits()["validation"])),
        }
    dump(PRIVATE / "scores_private.json", records)
    dump(PRIVATE / "run_counts.json", counts)
    print("Auto grades:", dict(Counter(v["outcome"] for d in records.values() for v in d.values())))


def select():
    ids = scan_ids()
    scores = read(PRIVATE / "scores_private.json")
    review_path = PLAN / "grade_review.json"
    reviews = read(review_path) if review_path.exists() else {}
    for pos, q in enumerate(ids, 1):
        for m, r in scores[q].items():
            key = f"S{pos:02}-{m}"
            if key in reviews:
                if r["outcome"] != "unknown":
                    raise ValueError("Manual change to determinate grade")
                r["outcome"], r["basis"] = reviews[key]
    strata = {s: [] for s in ("mixed", "both_correct", "both_incorrect", "unknown")}
    for q in ids:
        outcomes = sorted(scores[q][m]["outcome"] for m in MODELS)
        s = (
            "unknown"
            if "unknown" in outcomes
            else "mixed"
            if outcomes[0] != outcomes[1]
            else "both_" + outcomes[0]
        )
        strata[s].append(q)
    chosen = []
    for name, limit in read(PLAN / "plan.json")["sampling"]["strata"]:
        for q in strata[name][:limit]:
            chosen.append(
                {"case": f"V{len(chosen) + 1:02}", "qid": q, "stratum": name, "scores": scores[q]}
            )
    dump(PRIVATE / "chosen.json", chosen)
    dump(PRIVATE / "strata.json", {k: len(v) for k, v in strata.items()})
    print("Strata sizes:", {k: len(v) for k, v in strata.items()}, "selected:", len(chosen))


def decode_return(out):
    if out is None:
        return None
    if isinstance(out, str):
        return decrypt(out)
    if isinstance(out, list):
        return [
            {**x, "text": decrypt(x["text"])}
            if isinstance(x, dict) and isinstance(x.get("text"), str)
            else x
            for x in out
        ]
    raise ValueError("Unknown output type")


def documents(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if isinstance(value, dict):
        if "docid" in value:
            value = [value]
        else:
            value = value.get("results", value.get("documents", []))
    if not isinstance(value, list):
        return []
    docs = []
    for item in value:
        if not isinstance(item, dict):
            continue
        if "docid" not in item and "text" in item:
            docs.extend(documents(item["text"]))
        elif "docid" in item:
            body = item.get("snippet", item.get("text"))
            docs.append(
                {
                    "rank": len(docs) + 1,
                    "docid": str(item["docid"]),
                    "text": body,
                    "window_sha256": sha(body.encode()) if isinstance(body, str) else None,
                }
            )
    return docs


def trace():
    chosen = {x["qid"]: x for x in read(PRIVATE / "chosen.json")}
    qa = read(PRIVATE / "projected_encrypted.json")
    for m in MODELS:
        with (RUNS / (m + ".jsonl")).open("rb") as f:
            for i, line in enumerate(f, 1):
                row = json.loads(line)
                q = str(row["query_id"])
                if q not in chosen:
                    continue
                case = chosen[q]
                score = case["scores"][m]
                if sha(line) != score["line_sha256"] or i != score["line"]:
                    raise ValueError("Trace locators differ")
                question = decrypt(qa[q]["query"])
                calls = []
                events = []
                for j, e in enumerate(row["result"]):
                    event = {"index": j, "type": e["type"], "output_null": e.get("output") is None}
                    if e["type"] == "tool_call":
                        raw = e.get("arguments")
                        try:
                            args = json.loads(raw) if isinstance(raw, str) else raw
                        except ValueError:
                            args = None
                        try:
                            visible = decode_return(e.get("output"))
                            error = None
                        except (ValueError, UnicodeError, TypeError):
                            visible = None
                            error = "undecodable"
                        call = {
                            "index": j,
                            "position": len(calls) + 1,
                            "name": e.get("tool_name"),
                            "arguments_raw": raw,
                            "arguments": args,
                            "visible": visible,
                            "docs": documents(visible),
                            "decode_error": error,
                        }
                        calls.append(call)
                    events.append(event)
                record = {
                    "case": case["case"],
                    "model": m,
                    "qid": q,
                    "question": question,
                    "calls": calls,
                    "events": events,
                    "status": row["status"],
                    "reported_search_count": row["search_counts"],
                }
                dump(PRIVATE / "timelines" / f"{case['case']}-{m}.json", record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["questions", "screen", "select", "trace"])
    cmd = parser.parse_args().command
    {"questions": questions, "screen": screened, "select": select, "trace": trace}[cmd]()
