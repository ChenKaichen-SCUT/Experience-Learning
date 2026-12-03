"""Freeze first answers before opening evaluation material. Index only visible observations."""

import argparse
import re

from common import canonical, dump, read, sha
from fd3_inspect import doc_key
from fd5_paths import FD, REPORT, P, iso

CATEGORIES = (
    "C_wrong_B_correct",
    "C_correct_B_wrong",
    "CA_discordant",
    "CB_both_wrong",
    "CB_both_correct",
)
SUPPORT = {
    "supported_correct",
    "correct_partial_disambiguation",
    "correct_unsupported",
    "incorrect_supported_or_misbound",
    "incorrect_unsupported",
    "unknown",
}


def outcome(left, right):
    if left is None or right is None:
        return "unknown"
    return {
        (False, True): "rescued",
        (True, False): "regressed",
        (True, True): "both_correct",
        (False, False): "both_wrong",
    }[left, right]


def select(matrix):
    buckets = {k: [] for k in CATEGORIES}
    for case, (a, b, c) in sorted(matrix.items()):
        cb, ca = outcome(b, c), outcome(a, c)
        for flag, key in [
            (cb == "regressed", CATEGORIES[0]),
            (cb == "rescued", CATEGORIES[1]),
            (ca in ("regressed", "rescued"), CATEGORIES[2]),
            (cb == "both_wrong", CATEGORIES[3]),
            (cb == "both_correct", CATEGORIES[4]),
        ]:
            if flag:
                buckets[key].append(case)
    chosen = list(dict.fromkeys(v[0] for v in buckets.values() if v))
    return {
        "eligible": buckets,
        "selected": chosen,
        "first_per_category": {k: next(iter(v), None) for k, v in buckets.items()},
    }


def freeze_results():
    end = read(FD / "system/main_end.json")
    path = REPORT / "primary_seal.json"
    matrix = {}
    records = {}
    for item in read(P / "sample_manifest.redacted.json")["cases"]:
        case = item["case"]
        scores = []
        for arm in "ABC":
            rid = case + "-" + arm
            run = FD / "runs" / (rid + ".trajectory.json")
            score = FD / "scoring" / (rid + ".judgment.json")
            grade = read(score) if score.exists() else {}
            if grade and (
                not run.exists() or sha(run.read_bytes()) != grade["trajectory_sha256"]
            ):
                raise ValueError("Judgment differs from sealed trajectory")
            records[rid] = {
                "status": read(run)["status"] if run.exists() else "not_started",
                "correct": grade.get("correct"),
                "trajectory_sha256": sha(run.read_bytes()) if run.exists() else None,
                "judgment_sha256": sha(score.read_bytes()) if score.exists() else None,
            }
            scores.append(grade.get("correct"))
        matrix[case] = scores
    seal = {
        "queue_end": end,
        "arms": records,
        "review": select(matrix),
        "result_sha256": sha(canonical(records)),
    }
    if path.exists():
        old = read(path)
        if old != {**seal, "sealed_utc": old["sealed_utc"]}:
            raise RuntimeError("First-answer set changed")
        return old
    seal["sealed_utc"] = iso()
    dump(path, seal)
    return seal


def answer_origin(run):
    """Distinguish upstream final_answer from the provider's ordinary visible answer."""
    if not run.get("final_text"):
        return {"origin": "no_final_text", "undispatched_final_tool_calls": 0}
    rid = run["rid"]
    ident = rid + (
        "-close" if run["status"] == "budget_final" else f"-t{run['turns']:02d}"
    )
    msg = read(FD / "http" / (ident + ".response.json"))["choices"][0]
    content = msg["message"]
    text = run["final_text"].strip()
    n = len(content.get("tool_calls") or [])
    if text == (content.get("content") or "").strip():
        origin = "provider_visible_content"
    elif (
        not content.get("content")
        and run["status"] == "completed"
        and text == (content.get("reasoning_content") or "").strip()
    ):
        origin = "upstream_reasoning_fallback"
    else:
        raise ValueError("Unexplained source of upstream final answer")
    return {
        "origin": origin,
        "undispatched_final_tool_calls": n,
        "final_http_id": ident,
        "final_finish_reason": msg["finish_reason"],
        "provider_visible_characters": len(content.get("content") or ""),
    }


def observations(case, arm, history=None):
    """Iterate actual snippets and pages in action/rank order without assistant reasoning or answers."""
    base = history or FD
    path = base / "runs" / (case + "-" + arm + ".trajectory.json")
    if not path.exists():
        return
    for e in read(path)["tools"]:
        receipt = read(base / "retrievals" / (e["id"] + ".json"))
        if "docs" in receipt:
            for rank, d in enumerate(receipt["docs"], 1):
                yield {
                    "case": case,
                    "arm": arm,
                    "step": e["step"],
                    "turn": e["turn"],
                    "receipt": e["id"],
                    "rank": rank,
                    "page": None,
                    "doc": doc_key(d["docid"]),
                    "did": str(d["docid"]),
                    "kind": "search",
                    "text": d["snippet"],
                    "query": receipt["query"],
                }
        elif "text" in receipt.get("result", {}):
            d = receipt["result"]
            yield {
                "case": case,
                "arm": arm,
                "step": e["step"],
                "turn": e["turn"],
                "receipt": e["id"],
                "rank": None,
                "page": d["page"],
                "doc": doc_key(d["docid"]),
                "did": str(d["docid"]),
                "kind": "read",
                "text": d["text"],
                "query": None,
            }


def locator(ob, start=0, end=None):
    text = ob["text"]
    end = len(text) if end is None else end
    if not 0 <= start < end <= len(text):
        raise ValueError("Unusable evidence extent")
    return {
        **{
            k: ob[k] for k in ("receipt", "step", "turn", "rank", "page", "doc", "kind")
        },
        "window_sha256": sha(text.encode()),
        "character_range": [start, end],
        "passage_sha256": sha(text[start:end].encode()),
    }


def locate(case, arm, step, rank=None, pattern=None):
    ob = next(
        o for o in observations(case, arm) if o["step"] == step and o["rank"] == rank
    )
    if pattern is None:
        return locator(ob)
    match = re.search(pattern, ob["text"], re.IGNORECASE | re.DOTALL)
    if not match:
        raise ValueError(
            f"Missing private passage {case}-{arm} step {step} rank {rank}"
        )
    return locator(ob, *match.span())


def inspect(case, arm, pattern=None, final=False):
    seal = freeze_results()
    if case not in {
        i["case"] for i in read(P / "sample_manifest.redacted.json")["cases"]
    }:
        raise ValueError("Invalid case")
    print(read(P / "required_fields.json")["cases"][case])
    obs = list(observations(case, arm))
    last = None
    for ob in obs:
        if pattern:
            m = re.search(pattern, ob["text"], re.IGNORECASE)
            if not m:
                continue
            a, b = max(0, m.start() - 115), min(len(ob["text"]), m.end() + 180)
            print(
                ob["step"],
                ob["rank"],
                ob["page"],
                ob["doc"],
                " ".join(ob["text"][a:b].split()),
            )
        elif last != ob["step"]:
            print(
                ob["step"],
                "t",
                ob["turn"],
                ob["kind"],
                ob["query"] or ("page " + str(ob["page"])),
                ob["doc"],
            )
        last = ob["step"]
    if final:
        print("First score", seal["arms"][case + "-" + arm]["correct"])
        run = read(FD / "runs" / (case + "-" + arm + ".trajectory.json"))
        print(run["final_text"][:1800])
        print(
            "Isolated reference", read(FD / "scoring" / (case + ".gold.json"))["target"]
        )


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--case")
    arg.add_argument("--arm", default="C")
    arg.add_argument("--pattern")
    arg.add_argument("--final", action="store_true")
    args = arg.parse_args()
    if args.case:
        inspect(args.case, args.arm, args.pattern, args.final)
    else:
        print(freeze_results()["review"])
