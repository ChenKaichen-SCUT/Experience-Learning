"""Bind the analyst's field and decision coding to original private observations and the public manual."""

import re
from collections import Counter

from common import ART, ROOT, canonical, dump, jsonl, read, sha, table
from fd5_audit import SUPPORT, freeze_results, locate
from fd5_paths import FD, REPORT, P, iso


def resolve(ref):
    # Analyst input can contain protected search expressions. Published evidence contains hashes and offsets only.
    case, arm, step, rank, pattern = ref
    return locate(case, arm, step, rank, pattern)


def arm_code(correct, annotation):
    category = annotation["support"]
    if category not in SUPPORT:
        raise ValueError("Invalid evidence judgment")
    if (
        correct is not None
        and category != "unknown"
        and category.startswith("incorrect") != (correct is False)
    ):
        raise ValueError("Score label mismatch")
    anchors = [resolve(ref) for ref in annotation["refs"]]
    index = annotation.get("first")
    if index is not None and (not anchors or index >= len(anchors)):
        raise ValueError("First sufficient receipt unavailable")
    if category == "supported_correct" and index is None:
        raise ValueError("Missing sufficient evidence")
    return {
        "support": category,
        "note": annotation["note"],
        "evidence": anchors,
        "first_sufficient": None if index is None else anchors[index],
        "novel_required_fact_from_read": annotation.get("novel"),
        "extra_claims": annotation.get("extra_claims"),
    }


def rule_texts():
    full = (ART / "experience/deepseek/finder.md").read_text(encoding="utf8")
    records = {}
    key = None
    body = []
    for line in full.splitlines() + ["## END"]:
        match = re.match(r"^\[([A-Z]+-\d+)\]\s*::\s*(.*)", line)
        if line.startswith("## ") or match:
            if key:
                records[key] = sha("\n".join(body).strip().encode())
            key = match[1] if match else None
            body = [match[2]] if match else []
        elif key:
            body.append(line)
    assert set(records) == set(read(P / "config.redacted.json")["manual_ids"])
    return records


def freeze_review():
    seal = freeze_results()
    coded = read(FD / "analysis/coding.json")
    chosen = seal["review"]["selected"]
    path = REPORT / "main_review_seal.json"
    if path.exists():
        old = read(path)
        if sha(canonical(coded)) != old["private_coding_sha256"]:
            raise ValueError("Main analysis changed since sealing")
        return old
    reviews = {}
    for rid, a in seal["arms"].items():
        if rid not in coded["arms"]:
            if a["correct"] is not None:
                raise ValueError("Missing scored arm review " + rid)
        else:
            reviews[rid] = arm_code(a["correct"], coded["arms"][rid])
    events = []
    alignment = []
    manual = rule_texts()
    oldnotes = read(ROOT / "protocol/fd0/entry_notes.json")["entries"]
    for s in coded["states"]:
        rid = s["case"] + "-" + s["arm"]
        case = s["case"]
        turn = s["turn"]
        key = rid + f"-t{turn:02d}"
        if case not in chosen:
            raise ValueError("Unselected focal case")
        before = [resolve(ref) for ref in s["before"]]
        after = [resolve(ref) for ref in s["after"]]
        if any(x["turn"] >= turn for x in before) or any(
            x["turn"] != turn for x in after
        ):
            raise ValueError("Future evidence presented as a decision opportunity")
        decision = FD / "http" / (key + ".request.json")
        if not decision.is_file():
            raise ValueError("Unobserved decision")
        wire = read(decision)
        ref_values = [resolve(ref) for ref in s.get("counter_refs", [])]
        events.append(
            {
                k: s[k]
                for k in (
                    "case",
                    "arm",
                    "turn",
                    "missing",
                    "visible_state",
                    "action",
                    "feedback",
                    "success_contrast",
                    "prefix_comparability",
                    "alternative",
                    "limits",
                    "behavior",
                )
            }
            | {
                "id": key,
                "prior_locators": before,
                "action_locators": after,
                "comparison_locators": ref_values,
                "request_sha256": sha(decision.read_bytes()),
                "visible_prefix_sha256": sha(canonical(wire["messages"])),
                "operation_ids": [
                    e["id"]
                    for e in read(FD / "runs" / (rid + ".trajectory.json"))["tools"]
                    if e["turn"] == turn
                ],
            }
        )
        m = s["memory"]
        ids = m["ids"]
        if any(k not in manual for k in ids):
            raise ValueError("Nonexistent learned rule")
        alignment.append(
            {
                "state": key,
                "case": case,
                "arm": s["arm"],
                "manual_injected": s["arm"] in ("A", "C"),
                "system_sha256": sha(wire["messages"][0]["content"].encode()),
                "fixed_stages": m["fixed"],
                "learned_entries": [
                    {
                        "id": i,
                        "entry_sha256": manual[i],
                        "precondition": oldnotes[i][0],
                        "operation": oldnotes[i][1],
                        "exception": oldnotes[i][2],
                    }
                    for i in ids
                ],
                "applicability": m["applies"],
                "manifest_action": m["manifest_action"],
                "alternative_explanation": m["alternative"],
                "success_counterexample": s["success_contrast"],
            }
        )
    counts = Counter(s["case"] for s in events)
    if (
        len(events) > 15
        or set(counts) != set(chosen)
        or any(v > 3 for v in counts.values())
    ):
        raise ValueError("Focal state coverage differs from frozen categories")
    jsonl(REPORT / "decision_events.redacted.jsonl", events)
    jsonl(REPORT / "memory_alignment.jsonl", alignment)
    behavior = []
    allcases = sorted({k.split("-")[0] for k in seal["arms"]})
    for item in coded["behaviors"]:
        values = item["cases"]
        valid = {
            "observed",
            "opportunity_without_behavior",
            "no_opportunity",
            "unknown",
            "unreviewed",
        }
        if set(values) != set(allcases) or not set(values.values()) <= valid:
            raise ValueError("Question-level behavior denominator")
        n = Counter(values.values())
        behavior.append(
            dict(
                behavior=item["behavior"],
                scope=item["scope"],
                planned_questions=len(allcases),
                reviewed_opportunities=n["observed"]
                + n["opportunity_without_behavior"],
                **{k: n[k] for k in sorted(valid)},
                case_coding=" ".join(f"{c}={values[c]}" for c in allcases),
            )
        )
    if not behavior:
        raise ValueError("Missing case-level decomposition")
    table(REPORT / "behavior_counts.csv", list(behavior[0]), behavior)
    result = {
        "sealed_utc": iso(),
        "primary_result_sha256": seal["result_sha256"],
        "selected_cases": chosen,
        "first_per_category": seal["review"]["first_per_category"],
        "private_coding_sha256": sha(canonical(coded)),
        "arm_reviews": reviews,
        "decision_states": [r["id"] for r in events],
        "human_review": "Single outcome-aware reviewer; visible receipt and action pass first, final/reference and between-arm adjudication second. No independent blinded rating.",
        "full_document_audit": read(FD / "analysis/visibility_end.json"),
    }
    dump(path, result)
    return result
