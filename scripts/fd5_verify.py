"""Verify the FD5 protocol, billed traffic, authenticated histories and exact public release."""

import io
import json
import re
import subprocess
import tarfile
from collections import Counter
from datetime import datetime

from common import ART, ROOT, canonical, dump, read, sha
from fd5_paths import FD, REPORT, P, epoch, iso
from verify_release import CANARY, SECRET, phrases

BASE = "fec472df0915a04d4d314a6b81753fb324c7d836"
GUIDE = "docs/FINDER_FD5_READING_ENHANCED_EVALUATION_GUIDE.md"
MANIFEST = "reports/fd5/manifest.json"
REPORT_NAMES = {
    "README.md",
    "summary.md",
    "qualitative_cases.md",
    "research_candidates.md",
    "arm_results.jsonl",
    "paired_results.jsonl",
    "comparison_summary.json",
    "tool_usage.csv",
    "behavior_counts.csv",
    "decision_events.redacted.jsonl",
    "visibility_audit.redacted.jsonl",
    "memory_alignment.jsonl",
    "diagnostic_pairs.jsonl",
    "cost_summary.json",
    "calls.redacted.jsonl",
    "tool_calls.redacted.jsonl",
    "engineering_checks.json",
    "primary_seal.json",
    "main_review_seal.json",
    "retriever_preflight.json",
    "manifest.json",
}
PROTO_NAMES = {
    "plan.json",
    "config.redacted.json",
    "sample_manifest.redacted.json",
    "sources.lock.json",
    "price_snapshot.json",
    "review_rules.md",
    "diagnostic_plan.json",
    "required_fields.json",
    "api_schema.json",
    "provider_check.json",
}
SCRIPT_NAMES = {
    "fd5.py",
    "fd5_paths.py",
    "fd5_setup.py",
    "fd5_preflight.py",
    "fd5_service.py",
    "fd5_sample.py",
    "fd5_control.py",
    "fd5_http.py",
    "fd5_tools.py",
    "fd5_retrieve.py",
    "fd5_run.py",
    "fd5_schedule.py",
    "fd5_score.py",
    "fd5_audit.py",
    "fd5_diagnose.py",
    "fd5_visibility.py",
    "fd5_wire.py",
    "fd5_report.py",
    "fd5_verify.py",
    "fd5_review.py",
}


def names():
    optional = (
        {"protocol/fd5/diagnostic_skeleton.md"}
        if (P / "diagnostic_plan.json").is_file()
        and read(P / "diagnostic_plan.json")["states"]
        else set()
    )
    if (P / "diagnostic_amendment.json").exists():
        optional.add("protocol/fd5/diagnostic_amendment.json")
    if (P / "financial_authorization.json").exists():
        optional.add("protocol/fd5/financial_authorization.json")
    return optional | (
        {
            GUIDE,
            ".gitattributes",
            ".gitignore",
            "README.md",
            "project_state.json",
            "tests/test_fd5.py",
        }
        | {"scripts/" + x for x in SCRIPT_NAMES}
        | {"protocol/fd5/" + x for x in PROTO_NAMES}
        | {"reports/fd5/" + x for x in REPORT_NAMES}
    )


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def lines(path):
    return [
        json.loads(s) for s in path.read_text(encoding="utf8").splitlines() if s.strip()
    ]


def need(x, what):
    if not x:
        raise ValueError("FD5 verification failed: " + what)


def finances(ledger):
    from decimal import Decimal as D

    from fd5_http import conservative, cost_from_usage

    ids = set()
    phase = Counter()
    total = D(0)
    plan = read(P / "plan.json")
    counts = Counter()
    for r in ledger:
        need(r["id"] not in ids, "duplicate receipt")
        ids.add(r["id"])
        account = r["account"]
        counts[account, r["kind"] == "http"] += 1
        need(
            epoch(plan["start_utc"])
            <= epoch(r["start_utc"])
            <= epoch(
                plan[
                    "main_deadline_utc"
                    if account == "main"
                    else "experiment_cutoff_utc"
                ]
            ),
            "time at admission",
        )
        if r["kind"] != "http":
            continue
        reserved = D(str(r["reserved_usd"]))
        floor = D(str(r["closing_reserve_usd"]))
        need(
            abs(total - D(str(r["prior_exposure_usd"]))) < D("1e-11"),
            "total exposure progression",
        )
        need(
            abs(phase[account] - D(str(r["prior_phase_exposure_usd"]))) < D("1e-11"),
            "phase exposure progression",
        )
        if r.get("financial_authorization"):
            auth = read(P / "financial_authorization.json")
            need(
                r["case"] == auth["actor_case"]
                and r["arm"] in auth["states"][0]["order"]
                and r["start_utc"] >= auth["frozen_utc"],
                "prospective financial authorization for original state only",
            )
        else:
            need(
                total + reserved + floor <= D(str(plan["budget_usd"]))
                and phase[account] + reserved + floor
                <= D(str(plan["phase_caps"][account])),
                "original monetary caps",
            )
        path = FD / "http" / (r["id"] + ".request.json")
        need(sha(path.read_bytes()) == r["request_sha256"], "wire request")
        raw, bound, worst = conservative(read(path))
        need(
            raw == path.read_bytes()
            and bound == r["input_upper_tokens"]
            and abs(worst - reserved) < D("1e-12"),
            "reservation",
        )
        if r.get("private_response_sha256"):
            need(
                sha((FD / "http" / (r["id"] + ".response.json")).read_bytes())
                == r["private_response_sha256"],
                "wire response",
            )
        known = r.get("known_cost_usd")
        if known is not None:
            actual, band = cost_from_usage(
                r["usage"],
                datetime.fromisoformat(r["start_utc"]),
                datetime.fromisoformat(r["finished_utc"]),
            )
            need(
                actual == known
                and band == r["billing_band"]
                and D(str(known)) <= reserved,
                "usage-pricing arithmetic",
            )
            need(
                r["usage"]["prompt_tokens"] <= bound
                and r["usage"]["completion_tokens"] <= r["output_upper_tokens"],
                "token bounds",
            )
        amount = reserved if known is None else D(str(known))
        phase[account] += amount
        total += amount
    for (a, h), n in counts.items():
        need(n <= plan["http_caps" if h else "tool_caps"][a], "operation cap")
    return float(total)


def public_check():
    data = read(REPORT / "comparison_summary.json")
    arms = lines(REPORT / "arm_results.jsonl")
    pairs = lines(REPORT / "paired_results.jsonl")
    samples = read(P / "sample_manifest.redacted.json")["cases"]
    n = len(samples)
    need(
        len(arms) == 3 * n and len({(a["case"], a["arm"]) for a in arms}) == 3 * n,
        "all planned arms",
    )
    need(len(pairs) == 2 * n, "two complete comparisons")
    from fd5_report import comparisons

    p, s = comparisons(arms)
    need(p == pairs and s == data["comparisons"], "recomputed paired tables")
    visible = [dict(a, correct=a["visible_only_correct"]) for a in arms]
    need(
        comparisons(visible)[1] == data["visible_only_sensitivity"],
        "visible-only sensitivity",
    )
    local = lines(REPORT / "diagnostic_pairs.jsonl")
    need(
        len(local) <= 2
        and len({(r["case"], r["source_arm"], r["before_turn"]) for r in local})
        == len(local),
        "distinct historical states",
    )
    for row in local:
        need(
            len(row["arms"]) == 3
            and {a["arm"][-1] for a in row["arms"]} == {"B", "K", "C"},
            "three local conditions",
        )
        need(
            all(
                a["total_tool_attempts"] <= 4 and a["decisions"] <= 4
                for a in row["arms"]
            ),
            "local attempt budget",
        )
    for x in s.values():
        need(
            sum(
                x[k]
                for k in (
                    "rescued",
                    "regressed",
                    "both_correct",
                    "both_wrong",
                    "unknown",
                )
            )
            == n,
            "pair denominator",
        )
    review = read(REPORT / "main_review_seal.json")
    need(
        len(review["selected_cases"]) <= 5
        and len(lines(REPORT / "decision_events.redacted.jsonl")) <= 15,
        "deep review caps",
    )
    vis = lines(REPORT / "visibility_audit.redacted.jsonl")
    need(
        len(vis) <= 18
        and max(Counter(r["case"] for r in vis).values(), default=0) <= 3,
        "document review budget",
    )
    need(
        len(lines(REPORT / "memory_alignment.jsonl"))
        == len(lines(REPORT / "decision_events.redacted.jsonl")),
        "memory-state review",
    )
    calls = lines(REPORT / "calls.redacted.jsonl")
    tool = lines(REPORT / "tool_calls.redacted.jsonl")
    need(
        all("provider_request_id" not in r for r in calls), "provider request redaction"
    )
    need(len(calls) <= 696 and len(tool) <= 624, "global attempt counts")
    need(
        read(REPORT / "cost_summary.json")["http_attempts"] == len(calls),
        "HTTP denominator",
    )
    return n


def deployed_patches():
    vendor = ROOT / "vendor/finder"
    lock = read(ROOT / "protocol/fd2/config.redacted.json")
    out = {}
    for patch, expected in (
        ("fd2_environment.patch", lock["shared_environment_patch_sha256"]),
        ("fd2_checkpoint.patch", lock["intervention"]["checkpoint_patch_sha256"]),
    ):
        value = (ROOT / "patches" / patch).read_bytes()
        paths = [
            s.decode()
            for s in re.findall(
                rb"^diff --git a/[^ ]+ b/([^\r\n]+)", value, re.MULTILINE
            )
        ]
        deployed = subprocess.check_output(
            ["git", "-C", str(vendor), "diff", "--no-color", "HEAD", "--", *paths],
            stderr=subprocess.DEVNULL,
        )
        need(
            paths
            and sha(value) == expected
            and deployed.splitlines() == value.splitlines(),
            "deployed upstream patch " + patch,
        )
        out[patch] = expected
    return out


def historical_integrity():
    """Verify old wire hashes and the set of logical attempts with a read-only SQLite connection."""
    import sqlite3
    from contextlib import closing

    out = {}
    for stage in ("fd2", "fd3", "fd4"):
        root = FD.parent / stage
        old_files = (
            git("ls-tree", "--name-only", BASE + ":reports/" + stage)
            .decode()
            .splitlines()
        )
        counts = Counter()
        identifiers = set()
        with closing(
            sqlite3.connect(
                (root / "ledger/attempts.sqlite").as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            private = {
                r["id"]: r
                for (t,) in db.execute("SELECT value FROM attempts")
                if (r := json.loads(t))
            }
        for name in (n for n in old_files if "calls" in n and n.endswith(".jsonl")):
            for line in git(
                "show", BASE + ":reports/" + stage + "/" + name
            ).splitlines():
                r = json.loads(line)
                ident = r["id"]
                identifiers.add(ident)
                for key, suffix in (
                    ("request_sha256", ".request.json"),
                    ("private_response_sha256", ".response.json"),
                    ("visible_sha256", ".json"),
                ):
                    if not r.get(key):
                        continue
                    tool = key == "visible_sha256"
                    path = root / ("retrievals" if tool else "http") / (ident + suffix)
                    data = (
                        read(path)["tool_str"].encode() if tool else path.read_bytes()
                    )
                    need(
                        sha(data) == r[key] == private[ident][key],
                        "archived receipt " + stage,
                    )
                    counts["tool_returns" if tool else "wire_files"] += 1
        need(identifiers == set(private), "archived attempt set " + stage)
        out[stage] = dict(**counts, logical_attempts=len(identifiers))
    return out


def fallback_audit(ledger):
    from search_ttl.agent.search_agent import _looks_like_final_answer

    counts = {
        a: {
            "empty_visible_tool_rounds": 0,
            "matching_upstream_stop_pattern": 0,
            "cases": [],
        }
        for a in "ABC"
    }
    for r in ledger:
        a = r.get("arm")
        if (
            a not in counts
            or r["kind"] != "http"
            or r["purpose"] != "actor"
            or r["status"] != "ok"
        ):
            continue
        message = read(FD / "http" / (r["id"] + ".response.json"))["choices"][0][
            "message"
        ]
        if message.get("tool_calls") and not message.get("content"):
            counts[a]["empty_visible_tool_rounds"] += 1
            if _looks_like_final_answer(message.get("reasoning_content") or ""):
                counts[a]["matching_upstream_stop_pattern"] += 1
                counts[a]["cases"].append(r["case"])
    return counts


def private_checks():

    from fd2_upstream import evaluation
    from fd5_audit import freeze_results
    from fd5_control import rows
    from fd5_diagnose import plans, skeleton
    from fd5_report import public_rows
    from fd5_run import experience
    from fd5_sample import selection
    from fd5_wire import replay
    from search_ttl.agent.prompts import render_system_prompt

    seal = freeze_results()
    frozen = read(P / "config.redacted.json")
    ledger = rows()
    indexed = {r["id"]: r for r in ledger}
    t = finances(ledger)
    need(
        list(public_rows(r for r in ledger if r["kind"] == "http"))
        == lines(REPORT / "calls.redacted.jsonl"),
        "all HTTP rows",
    )
    need(
        list(public_rows(r for r in ledger if r["kind"] != "http"))
        == lines(REPORT / "tool_calls.redacted.jsonl"),
        "all tool rows",
    )
    sample = read(P / "sample_manifest.redacted.json")
    excluded, items, pools = selection()
    need(
        sample["initial_eligible_pools"] == pools
        and len(excluded) == sample["excluded_count"],
        "sample pools",
    )
    earliest = min(r["start_utc"] for r in ledger if r["purpose"] == "actor")
    need(
        sample["frozen_utc"] < earliest
        and read(P / "required_fields.json")["frozen_utc"] < earliest,
        "prospective freeze",
    )
    need(
        skeleton()["full_entries"] == {"FIND": 10, "VERIFY": 1, "DECIDE": 5},
        "learned manual versus skeleton",
    )
    need(
        experience("A") == experience("C") and experience("B") == "",
        "manual allocation",
    )
    count = 0
    for pub, priv in zip(sample["cases"], items, strict=True):
        c = pub["case"]
        q = read(FD / "runs" / (c + ".input.json"))
        gold = read(FD / "scoring" / (c + ".gold.json"))
        need(
            set(q) == {"case", "question"}
            and sha(q["question"].encode()) == pub["question_sha256"],
            "clean question input",
        )
        need(
            sha(priv["qid"].encode()) == pub["qid_sha256"]
            and gold["qid"] == priv["qid"]
            and gold["qid"] not in excluded,
            "selected ID",
        )
        last = None
        for arm in pub["order"]:
            rid = c + "-" + arm
            path = FD / "runs" / (rid + ".trajectory.json")
            if not path.exists():
                continue
            run = read(path)
            first_path = FD / "http" / (rid + "-t01.request.json")
            if first_path.exists():
                first = read(first_path)
                need(
                    len(first["messages"]) == 2
                    and sha(first["messages"][0]["content"].encode())
                    == frozen["system_sha256"][arm]
                    and sha(canonical(first["tools"])) == frozen["schemas_sha256"][arm],
                    "frozen official system and advertised tools",
                )
            state = replay(c, arm, ledger=indexed)
            count += 1
            if last:
                need(last <= run["start_utc"], "serial arm order")
            last = run["end_utc"]
            need(
                run["prior_turns"] == 0
                and run["prior_searches"] == 0
                and run["decision_limit"] == 50
                and run["tool_limit"] == 50
                and run["read_limit"] == 8,
                "from scratch and common budgets",
            )
            need(
                run["read_attempts"] <= 8
                and run["used"] <= 50
                and run["turns"] <= 50
                and (arm != "A" or run["pages"] == 0),
                "per arm bounds",
            )
            if run["status"] not in ("infrastructure_error", "truncated"):
                need(run["used"] == state.used, "complete tool linkage")
            from fd5_audit import answer_origin

            origin = answer_origin(run)
            if origin["origin"] == "upstream_reasoning_fallback":
                need(
                    origin["provider_visible_characters"] == 0
                    and origin["final_finish_reason"] == "tool_calls"
                    and origin["undispatched_final_tool_calls"] > 0,
                    "documented upstream fallback",
                )
            grade = read(FD / "scoring" / (rid + ".judgment.json"))
            need(
                grade["trajectory_sha256"] == sha(path.read_bytes()), "grade provenance"
            )
            if "grade-" + rid in indexed:
                g = read(FD / "http" / ("grade-" + rid + ".request.json"))
                judge = evaluation("judge")
                need(
                    g["messages"]
                    == [
                        {
                            "role": "user",
                            "content": judge.render_grader_prompt(
                                question=q["question"],
                                response=run["final_text"],
                                correct_answer=gold["target"],
                            ),
                        }
                    ]
                    and "tools" not in g,
                    "isolated original grader",
                )
    local = 0
    for item in (state for plan in plans() for state in plan["states"]):
        b = replay(
            item["case"], item["source_arm"], item["before_turn"], ledger=indexed
        )
        need(
            sha(canonical(b.wire[1:])) == item["shared_history_sha256"],
            "frozen authentic local boundary",
        )
        for arm in item["order"]:
            rid = item["case"] + "-" + arm
            path = FD / "runs" / (rid + ".trajectory.json")
            if not path.exists():
                continue
            replay(item["case"], arm, base=b, ledger=indexed)
            req = FD / "http" / (rid + "-t01.request.json")
            if req.exists():
                need(
                    read(req)["messages"]
                    == [
                        {
                            "role": "system",
                            "content": render_system_prompt(experience(arm)),
                        },
                        *b.wire[1:],
                    ],
                    "only local system differed",
                )
            u = read(path)
            need(
                u["used"] <= min(4, 50 - b.used)
                and u["turns"] <= min(4, 50 - b.turns)
                and u["read_attempts"] <= min(4, 8 - b.reads),
                "local caps",
            )
            local += int(req.exists())
    return {
        "deployed_patches": deployed_patches(),
        "previous_stage_hashes": historical_integrity(),
        "reasoning_fallback_counts": fallback_audit(ledger),
        "actual_local_states": len(
            {
                (item["case"], item["source_arm"], item["before_turn"])
                for plan in plans()
                for item in plan["states"]
            }
        ),
        "checkpoint_injection_disabled": True,
        "authenticated_primary_histories": count,
        "authenticated_local_histories": local,
        "private_http_and_tools": len(ledger),
        "exposure_usd": t,
        "provider_matches_fd4": read(P / "provider_check.json")["actual_provider"]
        == read(P / "provider_check.json")["fd4_provider"],
        "actual_page_source_comparison": True,
        "empty_initial_histories_verified": True,
        "protected_answers_used_only_in_isolated_grading_and_posthoc_review": True,
        "unique_requests_and_tool_ids_with_batch_matching": True,
        "all_wires_retained_privately": True,
        "release_verification_utc": iso(),
        "visibility_timing": read(FD / "analysis/visibility_end.json"),
        "queue_stop": seal["queue_end"],
        "main_deadline_utc": read(P / "plan.json")["main_deadline_utc"],
    }


def protected(material):
    keys = set()
    qs = set()
    answers = set()
    text_grams = {}
    for name, data in material.items():
        need(
            not SECRET.search(data)
            and not CANARY.search(data)
            and (ROOT / "api.txt").read_bytes().strip() not in data,
            "credential / canary " + name,
        )
        txt = data.decode("utf-8-sig").casefold()
        need(
            not re.search(r'["\']docid["\']\s*:\s*["\']?\d{3,}', txt),
            "raw document ID " + name,
        )
        if name == "protocol/fd5/diagnostic_skeleton.md":
            need(
                sha(data)
                == read(P / "diagnostic_plan.json")["skeleton"]["skeleton_sha256"]
                and data == (FD / "runtime/skeleton.md").read_bytes(),
                "authorized fixed manual excerpt",
            )
            text_grams[name] = set()
        else:
            text_grams[name] = set(phrases(txt))
        keys.update(text_grams[name])
    # Existing published prompt/adapter phrases are safe. Never whitelist generated findings.
    exempt = set(phrases((ROOT / GUIDE).read_text(encoding="utf8")))
    for name in (
        "scripts/fd3_run.py",
        "scripts/fd4_tools.py",
        "scripts/fd4_http.py",
        "scripts/fd4_review.py",
    ):
        exempt.update(phrases(git("show", BASE + ":" + name).decode()))
    keys -= exempt
    # Deduplicate before tokenizing common retrievals. Bound memory by the public release, not the corpus.
    sent = set()

    def compare(v):
        digest = sha(v.encode())
        if digest in sent:
            return
        sent.add(digest)
        for h in phrases(v):
            if h in keys:
                files = [name for name, grams in text_grams.items() if h in grams]
                raise ValueError("Protected text in " + str(files))

    compare((ART / "experience/deepseek/finder.md").read_text(encoding="utf8"))
    for p in (FD / "runs").glob("*.input.json"):
        qs.add(read(p)["question"].casefold())
        compare(read(p)["question"])
    for p in (FD / "scoring").glob("*.gold.json"):
        a = read(p)["target"].casefold().strip()
        if len(a) > 2:
            answers.add(a)
    for p in (FD / "retrievals").glob("*.json"):
        data = read(p)
        if data.get("query"):
            qs.add(data["query"].casefold().strip())
        for d in data.get("docs", []):
            compare(d["snippet"])
        compare(data.get("result", {}).get("text", ""))
    for p in (FD / "http").glob("*.response.json"):
        for c in read(p).get("choices", []):
            compare(c["message"].get("reasoning_content") or "")
    for r in read(FD / "analysis/visibility_private.json"):
        compare(r["private_prefix"])
        for m in r["matches"]:
            compare(m["context"])
    for name, data in material.items():
        t = data.decode("utf-8-sig").casefold()
        need(not any(q and q in t for q in qs), "private query or question " + name)
        need(
            not any(
                re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", t) for a in answers
            ),
            "raw reference " + name,
        )


def material(staged):
    paths = names()
    if staged:
        changed = set(
            git("diff", "--cached", "--name-only", BASE).decode().splitlines()
        )
        need(
            changed == paths, "staged path allowlist difference " + str(changed ^ paths)
        )
    return {
        n: (git("show", ":" + n) if staged else (ROOT / n).read_bytes())
        for n in sorted(paths)
        if n != MANIFEST
    }


def build_manifest():
    public_check()
    checks = private_checks()
    tests = subprocess.run(
        [
            str(FD.parent / "fd2/env/Scripts/python.exe"),
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_fd5.py",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    match = re.search(r"Ran (\d+) tests", tests.stderr)
    need(match is not None, "completed unit tests")
    checks["offline_unit_tests_passed"] = int(match[1])
    checks["service_stop"] = read(FD / "system/service_end.json")
    dump(REPORT / "engineering_checks.json", checks)
    files = material(False)
    protected(files)
    for private in (
        "api.txt",
        ".local/fd5/http/private.json",
        ".local/fd5/scoring/F01.gold.json",
    ):
        need(
            git("check-ignore", private).decode().strip() == private,
            "private paths ignored",
        )
    dump(
        ROOT / MANIFEST,
        {
            "base": BASE,
            "stage": "FD5",
            "created_utc": iso(),
            "files": {n: {"sha256": sha(v), "bytes": len(v)} for n, v in files.items()},
        },
    )


def verify(staged=False):
    public_check()
    files = material(staged)
    m = json.loads(git("show", ":" + MANIFEST)) if staged else read(ROOT / MANIFEST)
    need(set(files) == set(m["files"]), "manifest membership")
    for n, v in files.items():
        need(
            m["files"][n] == {"sha256": sha(v), "bytes": len(v)}, "published bytes " + n
        )
    if staged:
        protected(files | {MANIFEST: git("show", ":" + MANIFEST)})
    return len(files) + 1


def remote(commit):
    import requests

    ref = (
        git(
            "-c",
            "http.https://github.com.proxy=http://127.0.0.1:7897",
            "ls-remote",
            "--heads",
            "origin",
            "main",
        )
        .decode()
        .split()[0]
    )
    need(ref == commit, "remote main ref")
    url = (
        "https://codeload.github.com/ChenKaichen-SCUT/Experience-Learning/tar.gz/"
        + commit
    )
    r = requests.get(url, timeout=(8, 35))
    r.raise_for_status()
    hashes = {n: v["sha256"] for n, v in read(ROOT / MANIFEST)["files"].items()}
    hashes[MANIFEST] = sha((ROOT / MANIFEST).read_bytes())
    with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as ar:
        root = ar.getnames()[0].rstrip("/")
        for n, h in hashes.items():
            need(sha(ar.extractfile(root + "/" + n).read()) == h, "remote " + n)
    return {"commit": commit, "verified_files": len(hashes), "checked_utc": iso()}
