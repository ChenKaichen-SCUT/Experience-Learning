"""Verify FD1 publication bytes, denominators, source locators, request accounting and redaction."""

import argparse
import csv
import io
import json
import re
import subprocess
import tarfile
from collections import Counter
from datetime import datetime
from decimal import Decimal

from common import ART, LOCAL, ROOT, canonical, dump, read, sha
from verify_release import CANARY, SECRET, phrases

P = ROOT / "protocol/fd1"
R = ROOT / "reports/fd1"
PRIV = LOCAL / "fd1"
MANIFEST = "reports/fd1/manifest.json"
BASE = "701471632ad9f9a33f3ddeea120051f90f5ee088"
PROTOCOL = [
    "plan.json",
    "selection.lock.json",
    "sources.lock.json",
    "first_pass.json",
    "grade_review.json",
    "probe_plan.json",
    "case_review.json",
    "focal_events.json",
    "pair_review.json",
    "memory_review.json",
    "probe_review_blind.json",
]
OUTPUT = [
    "README.md",
    "source_inventory.json",
    "cases.redacted.jsonl",
    "decision_events.redacted.jsonl",
    "success_failure_pairs.jsonl",
    "behavior_counts.csv",
    "memory_coverage.jsonl",
    "local_probes.redacted.jsonl",
    "calls.redacted.jsonl",
    "cost_summary.json",
    "research_candidates.md",
    "qualitative_cases.md",
    "summary.md",
]
SCRIPTS = [
    "sources",
    "data",
    "review",
    "probe",
    "report",
    "receipts",
    "memory",
    "metadata",
    "verify",
]
FILES = {
    ".gitignore",
    ".gitattributes",
    "README.md",
    "project_state.json",
    "docs/FINDER_FD1_SUCCESS_FAILURE_COMPARISON_GUIDE.md",
}
FILES.update("protocol/fd1/" + n for n in PROTOCOL)
FILES.update("reports/fd1/" + n for n in OUTPUT)
FILES.update("scripts/fd1_" + n + ".py" for n in SCRIPTS)
D = Decimal


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args, **kwargs):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], **kwargs)


def read_files(staged):
    if staged:
        changed = {
            n.decode() for n in git("diff", "--cached", "--name-only", "-z", BASE).split(b"\0") if n
        }
        require(
            changed == FILES | {MANIFEST},
            "Staged diff from FD0 has missing or unexpected paths: "
            + str(changed ^ (FILES | {MANIFEST})),
        )
        return {k: git("show", ":" + k) for k in FILES}
    return {k: (ROOT / k).read_bytes() for k in FILES}


def include_published_history(files):
    """A removed secret could still be transferred in an intermediate Git object."""
    material = dict(files)
    seen = {sha(data) for data in files.values()}
    for commit in git("rev-list", BASE + "..HEAD", text=True).splitlines():
        names = git(
            "diff-tree", "--no-commit-id", "--name-only", "--diff-filter=AM", "-r", "-z", commit
        )
        for name in filter(None, names.decode().split("\0")):
            require(name in FILES | {MANIFEST}, "Unexpected FD1 history path: " + name)
            data = git("show", commit + ":" + name)
            digest = sha(data)
            if digest not in seen:
                material[name + "@" + commit[:12]] = data
                seen.add(digest)
    return material


def records(path, content):
    txt = content.decode("utf-8-sig")
    if path.endswith(".jsonl"):
        return len([line for line in txt.splitlines() if line.strip()])
    if path.endswith(".csv"):
        return len(list(csv.DictReader(io.StringIO(txt))))
    return None


def file_index(files):
    return {
        k: {"sha256": sha(v), "bytes": len(v), "data_rows": records(k, v)}
        for k, v in sorted(files.items())
    }


def lines(blob):
    return [json.loads(l) for l in blob.splitlines() if l]


def public_checks(files):
    def js(key):
        return json.loads(files[key])

    def out(name):
        return lines(files["reports/fd1/" + name])

    cases = out("cases.redacted.jsonl")
    events = out("decision_events.redacted.jsonl")
    pairs = out("success_failure_pairs.jsonl")
    inv = js("reports/fd1/source_inventory.json")
    require(
        len(cases) == 12 and len({(c["case"], c["model"]) for c in cases}) == 12,
        "Unpaired run or duplicate",
    )
    require(
        len(pairs) == 6
        and all(len({c["model"] for c in cases if c["case"] == p["case"]}) == 2 for p in pairs),
        "Incomplete pairs",
    )
    require(
        Counter(c["outcome"] for c in cases) == {"correct": 6, "incorrect": 6},
        "Incorrect outcome totals",
    )
    require(
        all(p["same_question"] and not p["same_model_configuration"] for p in pairs),
        "External configuration claims",
    )
    for p in pairs:
        for field, expected in [("fail_move", "incorrect"), ("success_move", "correct")]:
            for m in p[field]:
                require(
                    any(e["event_id"] == m["event_id"] for e in events), "Unresolved paired move"
                )
                require(
                    any(
                        c["case"] == p["case"]
                        and c["model"] == m["model"]
                        and c["outcome"] == expected
                        for c in cases
                    ),
                    "Outcome/move mismatch",
                )
    require(
        len(events) == inv["focal_events"] <= 32
        and len({e["event_id"] for e in events}) == len(events),
        "Focal state count",
    )
    require(
        sum(c["searches"] for c in cases) == inv["original_tool_calls"] == 344, "Search denominator"
    )
    require(
        inv["window_appearances"] == 5 * inv["original_tool_calls"] and not inv["decode_errors"],
        "Window count mismatch",
    )
    require(
        all(len(e["windows"]) == 5 and e["remaining_budget"] is None for e in events),
        "Lost return or invented budget",
    )
    sel = js("protocol/fd1/selection.lock.json")
    require(
        len(sel["early_prefixes"]) == 12 and len(sel["selected"]) == 6, "Selection lock mismatch"
    )
    by_case = {c["case"]: c for c in sel["selected"]}
    for c in cases:
        require(
            by_case[c["case"]]["record_sha256"][c["model"]] == c["encrypted_row_sha256"],
            "Record hash mismatch",
        )
    qids = {c["case"] for c in cases}
    count_rows = list(
        csv.DictReader(io.StringIO(files["reports/fd1/behavior_counts.csv"].decode()))
    )
    for row in count_rows:

        def outcome(c, kind=row["behavior_id"]):
            a = c["window_audit"]["first_gold"]
            if kind == "reference_document_visible":
                return a is not None
            if kind == "immediate_named_link_query":
                return c["immediate_named_link_query"]
            if kind == "first_gold_same_window_returned_twice_more":
                return (
                    None
                    if not a or c["searches"] - a["step"] < 2
                    else a["further_distinct_queries"] >= 2
                )
            raise ValueError("Undefined behavior")

        both = []
        for side, grade in [("success", "correct"), ("failure", "incorrect")]:
            subset = [c for c in cases if c["outcome"] == grade]
            eligible = [c for c in subset if outcome(c) is not None]
            yes = [c for c in eligible if outcome(c)]
            eq = {c["case"] for c in eligible}
            yq = {c["case"] for c in yes}
            require(
                [
                    int(row[f"{k}_{side}_{unit}"])
                    for k, unit in [
                        ("eligible", "qids"),
                        ("observed", "qids"),
                        ("eligible", "runs"),
                        ("observed", "runs"),
                    ]
                ]
                == [len(eq), len(yq), len(eligible), len(yes)],
                "Behavior denominator: " + row["behavior_id"],
            )
            require(
                int(row[f"no_opportunity_{side}_qids"]) == len({c["case"] for c in subset} - eq),
                "Opportunity denominator",
            )
            both.append(eq)
        require(
            len(both[0] & both[1]) == int(row["same_qid_mixed_pairs"])
            and int(row["same_config_pairs"]) == 0,
            "Pair denominator",
        )
    plan = js("protocol/fd1/plan.json")
    design = js("protocol/fd1/probe_plan.json")
    require(
        plan["sampling_receipt_after_screening"]["selection_lock_sha256"]
        == sha(files["protocol/fd1/selection.lock.json"]),
        "Sample lock bytes",
    )
    memory = out("memory_coverage.jsonl")
    require(
        len({v["entry"] for v in memory}) == 19
        and len({(v["state_group"], v["entry"]) for v in memory}) == 114,
        "Manual mapping incomplete",
    )
    ledger = out("calls.redacted.jsonl")
    probes = out("local_probes.redacted.jsonl")
    costs = js("reports/fd1/cost_summary.json")
    require(
        len(ledger)
        == len({l["call_id"] for l in ledger})
        == len(probes)
        == costs["actual_attempts"]
        == 10,
        "Request accounting",
    )
    spent = D(0)
    held = D(0)
    peak = D(0)
    previous_end = None
    sums = Counter()
    for l in ledger:
        reserve = D(str(l["reserved_usd"]))
        peak = max(peak, spent + held + reserve)
        require(peak <= D(str(plan["probe"]["limits"]["new_usd"])), "Overspent reservations")
        start = datetime.fromisoformat(l["started_utc"])
        end = datetime.fromisoformat(l["finished_utc"])
        require(
            start < datetime.fromisoformat(plan["no_new_model_after_utc"]) and start <= end,
            "Request time gate",
        )
        require(
            previous_end is None or previous_end <= start, "Unexpected overlapping reservations"
        )
        previous_end = end
        require(
            l["endpoint"]
            in ("https://api.deepseek.com/models", "https://api.deepseek.com/chat/completions"),
            "Unexpected destination",
        )
        if l["known_cost_usd"] is None:
            held += reserve
            continue
        amount = D(str(l["known_cost_usd"]))
        spent += amount
        if l["purpose"] == "model_list":
            require(amount == 0 and l["http_status"] == 200, "Model list request")
            continue
        u = l["usage"]
        sums.update(u)
        hit = u["prompt_cache_hit_tokens"]
        miss = u["prompt_cache_miss_tokens"]
        output = u["completion_tokens"]
        require(
            5 <= start.hour < 6
            and start.date() == end.date()
            and end.hour == 5
            and l["billing_band"] == "offpeak",
            "Tariff window",
        )
        rates = [D(str(v)) for v in design["pricing_usd_per_million"]["offpeak"]]
        require(
            sum(n * rate for n, rate in zip([hit, miss, output], rates)) / D(1000000)
            == amount
            <= reserve,
            "Usage×tariff mismatch",
        )
        require(
            hit + miss == u["prompt_tokens"] <= l["input_bound_tokens"]
            and output <= l["max_output_tokens"]
            and hit + miss + output == u["total_tokens"]
            and (l["reasoning_tokens_included"] or 0) <= output,
            "Token reconciliation",
        )
    require(
        spent == D(str(costs["known_cost_usd"]))
        and held == D(str(costs["unsettled_holds_usd"]))
        and peak == D(str(costs["maximum_spend_plus_inflight_reservation_usd"]))
        and dict(sums) == costs["tokens"],
        "Cost summary mismatch",
    )
    require(
        datetime.fromisoformat(costs["analysis_release_preparation_frozen_utc"])
        <= datetime.fromisoformat(plan["deadline_utc"]),
        "Release freeze over time limit",
    )
    actors = [p for p in probes if p["purpose"] == "actor"]
    require(
        len(actors) == 8 <= plan["probe"]["limits"]["max_actor"]
        and sum(p["n_actions"] for p in actors) == 18,
        "Actor or action count",
    )
    for s in design["states"]:
        arms = [p for p in actors if p["state"] == s["id"]]
        require(
            {p["arm"] for p in arms} == {"finder", "vanilla"} and len(arms) == 2, "Incomplete arms"
        )
        require(
            len(
                {
                    (
                        p["user_history_sha256"],
                        p["tool_schema_sha256"],
                        p["system_fingerprint"],
                        p["model_returned"],
                        p["reasoning_effort"],
                        p["max_tokens"],
                    )
                    for p in arms
                }
            )
            == 1,
            "Arms differ outside manual",
        )
        require(
            all(
                p["state_sha256"] == s["state_sha256"]
                and p["foreign_prefix"]
                and not p["tool_executions"]
                and p["action_kind"] == "tool_calls"
                and len(p["ordered_actions"]) == p["n_actions"]
                for p in arms
            ),
            "Unmeasured result claimed",
        )
        ids = {p["call_id"] for p in arms}
        require(
            len({l["system_sha256"] for l in ledger if l["call_id"] in ids}) == 2,
            "Identical systems in both arms",
        )
    state = js("project_state.json")
    require(
        state["completed_stage"] == "FD1"
        and not state["next_stage_authorized"]
        and state["previous_stage"]["completed_stage"] == "FD0",
        "State handoff",
    )
    return {
        "unique_questions": len(qids),
        "paired_histories": len(cases),
        "focal_events": len(events),
        "behavior_rows": len(count_rows),
        "manual_state_entry_pairs": len(memory),
        "http_attempts": len(ledger),
        "actor_decisions": len(actors),
        "actor_searches_executed": 0,
        "verified_cost_usd": float(spent),
        "unsettled_usd": float(held),
    }


def private_checks(files):
    from fd1_review import load_trace, prefix
    from fd1_sources import RUNS, digest_file, scan_ids

    lock = json.loads(files["protocol/fd1/sources.lock.json"])
    selection = json.loads(files["protocol/fd1/selection.lock.json"])
    require(sha(canonical(scan_ids())) == selection["scan_hash"], "Scan fingerprint")
    chosen = read(PRIV / "chosen.json")
    scores = {s["case"]: s for s in chosen}
    for m, info in lock["external_runs"]["files"].items():
        fp = RUNS / (m + ".jsonl")
        require(
            fp.stat().st_size == info["bytes"] and digest_file(fp) == info["sha256"],
            "Official LFS object differs",
        )
        by_line = {s["scores"][m]["line"]: s["scores"][m]["line_sha256"] for s in chosen}
        with fp.open("rb") as f:
            for i, line in enumerate(f, 1):
                if i in by_line:
                    require(by_line[i] == sha(line), "Encrypted original row differs")
    protected = set()
    references = set()
    query_text = set()
    for s in read(PRIV / "scores_private.json").values():
        for score in s.values():
            protected.update(phrases(score["final"] or ""))
            ref = (score["target"] or "").strip()
            if len(ref) >= 5 and not ref.isdecimal():
                references.add(ref.casefold())
    for manual in (ART / "experience").glob("*/*"):
        protected.update(phrases(manual.read_text(encoding="utf-8")))
    for c in lines(files["reports/fd1/cases.redacted.jsonl"]):
        r = load_trace(c["case"] + "-" + c["model"])
        protected.update(phrases(r["question"]))
        require(len(r["calls"]) == c["searches"], "Private timeline counts")
        target = scores[c["case"]]["scores"][c["model"]]["target"].strip().casefold()
        matched = []
        for call in r["calls"]:
            q = call["arguments"]["query"].strip().casefold()
            if len(q.split()) >= 4:
                query_text.add(q)
            for d in call["docs"]:
                protected.update(phrases(d["text"]))
                if target in d["text"].casefold():
                    matched.append(call["position"])
        if c["case"] in ("V01", "V02", "V04"):
            require(
                (min(matched) if matched else None)
                == c["first_linked_reference_person_search_if_eligible"],
                "Person opportunity differs",
            )
    for e in lines(files["reports/fd1/decision_events.redacted.jsonl"]):
        r = load_trace(e["case"] + "-" + e["model"])
        n = e["search_number"]
        c = r["calls"][n - 1]
        require(
            e["original_event_index"] == c["index"]
            and e["after_prefix_sha256"] == sha(canonical(prefix(r, n)))
            and e["before_prefix_sha256"] == sha(canonical(prefix(r, n - 1))),
            "Focal prefix changed",
        )
        require(
            [w["window_sha256"] for w in e["windows"]] == [d["window_sha256"] for d in c["docs"]],
            "Rank or text changed",
        )
    for s in json.loads(files["protocol/fd1/probe_plan.json"])["states"]:
        require(
            s["state_sha256"] == sha(canonical(prefix(load_trace(s["run"]), s["after_search"]))),
            "Foreign prefix changed",
        )
    for path, data in files.items():
        text = data.decode("utf-8-sig").casefold()
        require(
            not any(h in protected for h in phrases(text)), "Protected 12-word passage: " + path
        )
        require(
            not any(q in text for q in query_text), "Historical search text in release: " + path
        )
        if path.startswith(("reports/fd1/", "protocol/fd1/")):
            require(
                not any(re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", text) for v in references),
                "Plain reference answer: " + path,
            )
    key = ROOT / "api.txt"
    if key.exists():
        secret = key.read_bytes().strip()
        require(
            not secret or all(secret not in data for data in files.values()),
            "Local secret in release",
        )
    return {
        "official_LFS_verified": 2,
        "source_rows_verified": 12,
        "protected_passage_scan": "passed",
        "selected_and_screened_reference_scan": "passed",
        "ranked_windows_and_prefixes": "passed",
    }


def common_scan(files):
    for k, data in files.items():
        require(
            not SECRET.search(data) and not CANARY.search(data),
            "Credential or benchmark canary: " + k,
        )
    forbidden_keys = {
        "query_id",
        "qid_private",
        "arguments_raw",
        "reasoning_content",
        "target",
        "gold_answer",
        "snippet",
        "question",
        "answer_text",
        "docid",
    }

    def check(v):
        if isinstance(v, dict):
            require(not forbidden_keys.intersection(v), "Raw fields in published data")
            for item in v.values():
                check(item)
        elif isinstance(v, list):
            for item in v:
                check(item)

    for k, data in files.items():
        if k.startswith("reports/fd1/") and k.endswith(".jsonl"):
            for row in lines(data):
                check(row)


def remote(commit, manifest):
    import requests

    require(bool(re.fullmatch(r"[0-9a-f]{40}", commit)), "Full commit required")
    base = "ChenKaichen-SCUT/Experience-Learning"
    r = requests.get(
        f"https://api.github.com/repos/{base}/git/ref/heads/main",
        params={"fd1_commit": commit},
        timeout=(5, 15),
    )
    r.raise_for_status()
    require(r.json()["object"]["sha"] == commit, "Remote main differs")
    r = requests.get(f"https://codeload.github.com/{base}/tar.gz/{commit}", timeout=(6, 30))
    r.raise_for_status()
    with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
        prefix = tar.getnames()[0].rstrip("/") + "/"
        for path, meta in manifest["files"].items():
            require(
                sha(tar.extractfile(prefix + path).read()) == meta["sha256"],
                "Remote file differs: " + path,
            )
        require(
            sha(tar.extractfile(prefix + MANIFEST).read()) == sha((ROOT / MANIFEST).read_bytes()),
            "Remote manifest differs",
        )
    print("Verified remote main, manifest and", len(manifest["files"]), "archived files at", commit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public-only",
        action="store_true",
        help="Verify published bytes and arithmetic without private sources",
    )
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--remote", metavar="FULL_COMMIT")
    args = parser.parse_args()
    require(
        not (args.write_manifest and (args.public_only or args.staged)),
        "Create manifest from locally verified working bytes",
    )
    files = read_files(args.staged)
    audit_files = include_published_history(files) if args.staged else files
    common_scan(audit_files)
    checks = public_checks(files)
    private = None if args.public_only else private_checks(audit_files)
    idx = file_index(files)
    if args.write_manifest:
        prior = git("rev-parse", "HEAD", text=True).strip()
        if (ROOT / MANIFEST).exists():
            prior = read(ROOT / MANIFEST)["pre_release_head"]
        manifest = {
            "schema": "FD1-v1",
            "algorithm": "SHA-256",
            "excluded": "manifest itself",
            "fd0_base": BASE,
            "pre_release_head": prior,
            "first_selection_commit": git("rev-parse", "283ec50", text=True).strip(),
            "frozen_probe_plan_commit": git("rev-parse", "df6c4dc", text=True).strip(),
            "verification": {"derived_public_data": checks, "private_source_audit": private},
            "files": idx,
        }
        dump(ROOT / MANIFEST, manifest)
    else:
        manifest = json.loads(git("show", ":" + MANIFEST)) if args.staged else read(ROOT / MANIFEST)
        require(
            manifest["files"] == idx and manifest["verification"]["derived_public_data"] == checks,
            "Manifest or regenerated outputs differ",
        )
    if args.staged:
        require(
            git("diff", "--cached", BASE, "--", "reports/fd0", "protocol/fd0") == b"",
            "Historical report or lock modified",
        )
        for p in (
            "api.txt",
            ".env",
            ".local/fd1/private.json",
            "weights.safetensors",
            "retriever.faiss",
        ):
            require(
                subprocess.run(
                    ["git", "-C", str(ROOT), "check-ignore", "-q", "--", p], check=False
                ).returncode
                == 0,
                "Missing Git protection",
            )
    if args.remote:
        remote(args.remote, manifest)
    print("FD1 verified", json.dumps(checks, ensure_ascii=False))


if __name__ == "__main__":
    main()
