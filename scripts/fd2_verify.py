"""Verify the FD2 release from staged/public bytes, private receipts and an optional remote archive."""

import argparse
import io
import json
import re
import subprocess
import tarfile
from collections import Counter
from decimal import Decimal

from common import ART, ROOT, canonical, dump, read, sha
from fd1_verify import file_index, git, lines, require
from fd2_control import FD, PROTO, rows
from fd2_retrieve import docs_from, visible_docs
from verify_release import CANARY, SECRET, phrases

BASE = "714b3cc0ec83c41a0cee29a9fc40d17bc242e510"
MANIFEST = "reports/fd2/manifest.json"
GUIDE = "docs/FINDER_FD2_LIVE_INTERVENTION_GUIDE.md"
FILES = {
    ".gitattributes",
    ".gitignore",
    "README.md",
    "project_state.json",
    GUIDE,
    "patches/fd2_environment.patch",
    "patches/fd2_checkpoint.patch",
    "tests/test_fd2.py",
    "tests/test_fd2_agent.py",
}
FILES.update(
    "scripts/fd2_" + s + ".py"
    for s in "control download http inventory launch model_access preflight prepare report retrieve review run score store trace_review upstream verify".split()
)
FILES.update(
    "protocol/fd2/" + s
    for s in (
        "plan.json sources.lock.json local_plan.json price_snapshot.json sample_manifest.redacted.json "
        "download_transport.json timing_amendment.json blind_receipt.json blind_findings.json intervention_decision.json "
        "frozen_checkpoint.txt config.redacted.json runtime.lock.json review_rules.md task_review.json"
    ).split()
)
FILES.update(
    "reports/fd2/" + s
    for s in (
        "README.md summary.md qualitative_cases.md first_transfer_snapshot.json download_inventory.json "
        "retriever_preflight.json local_query_comparison.jsonl paired_results.jsonl decision_events.redacted.jsonl "
        "behavior_counts.csv calls.redacted.jsonl search_calls.redacted.jsonl cost_summary.json"
    ).split()
)
D = Decimal


def public_checks(files):
    def proto(n):
        return json.loads(files["protocol/fd2/" + n])

    def report(n):
        return json.loads(files["reports/fd2/" + n])

    def entries(n):
        return lines(files["reports/fd2/" + n])

    pairs = entries("paired_results.jsonl")
    actions = entries("decision_events.redacted.jsonl")
    local = entries("local_query_comparison.jsonl")
    http = entries("calls.redacted.jsonl")
    search = entries("search_calls.redacted.jsonl")
    cost = report("cost_summary.json")
    schema = report("retriever_preflight.json")
    plan = proto("plan.json")
    require(
        [p["case"] for p in pairs]
        == [p["case"] for p in proto("sample_manifest.redacted.json")["cases"]],
        "Planned pair denominator",
    )
    require(
        len(pairs) == 3
        and all(len(p["arms"]) == 2 and p["same_initial_payload"] for p in pairs),
        "Paired initial conditions",
    )
    require(
        {q["id"]: q["query_sha256"] for q in local}
        == {q["id"]: q["query_sha256"] for q in proto("local_plan.json")["queries"]},
        "Local query identities",
    )
    require(
        len(local) == 4
        and all(
            len(q["ranked_windows"]) == 5
            and sum(w["window_previously_seen"] for w in q["ranked_windows"])
            == q["old_window_count"]
            for q in local
        ),
        "Real replay windows",
    )
    require(
        set(e["id"] for e in search if e["purpose"] == "local_replay")
        == {"local-" + q["id"] for q in local},
        "Real replay receipts",
    )
    inv = report("download_inventory.json")
    require(
        all(
            f["complete_verified"]
            and f["received_bytes"] == f["expected_bytes"]
            and f["verified_sha256"]
            for f in inv["files"]
        ),
        "Official resource digest coverage",
    )
    lock = proto("sources.lock.json")
    expected = {
        r["group"] + "/" + r["relative"]: r
        for r in [*lock["files"], lock["runtime_wheel"]]
    }
    require(
        {f["resource"] for f in inv["files"]} == set(expected), "Locked file inventory"
    )
    for f in inv["files"]:
        origin = expected[f["resource"]]
        require(f["received_bytes"] == origin["bytes"], "Source length differs")
        if origin.get("sha256"):
            require(
                f["verified_sha256"] == origin["sha256"], "Official source hash differs"
            )
    config = proto("config.redacted.json")
    intervention = proto("intervention_decision.json")
    require(
        config["finder_revision"] == lock["finder_code"]["revision"]
        and config["shared_environment_patch_sha256"]
        == sha(files["patches/fd2_environment.patch"])
        and intervention["checkpoint_patch_sha256"]
        == sha(files["patches/fd2_checkpoint.patch"])
        and intervention["checkpoint_text_sha256"]
        == sha(files["protocol/fd2/frozen_checkpoint.txt"].strip())
        and intervention["local_report_sha256"]
        == sha(files["reports/fd2/local_query_comparison.jsonl"]),
        "Frozen intervention or provenance changed",
    )
    require(
        schema["actual_exposed_tool"]["name"] == "search"
        and schema["readiness"]["tools"] == ["search"],
        "Published tool schema",
    )
    require(
        schema["actual_service"]["coverage_equal"]
        and schema["actual_service"]["index_rows"]
        == schema["actual_service"]["corpus_rows"]
        == 100195,
        "Actual index/corpus coverage",
    )
    cal = schema["readiness"]["calibration"]
    require(
        len(cal) == 3
        and all(k["same_rank_count"] == k["same_visible_windows"] == 5 for k in cal)
        and cal[0]["response_hash"] == cal[2]["response_hash"],
        "Actual repeat stability and external ranks",
    )
    require(
        len(search) == len({r["id"] for r in search}) <= plan["search_attempts"]
        and len(http) == len({r["id"] for r in http}) <= plan["paid_attempts"],
        "Attempt ceilings",
    )
    require(all(h["status"] != "pending" for h in http + search), "Unclosed attempt")
    spent = sum(
        (D(str(h["known_cost_usd"])) for h in http if h["known_cost_usd"] is not None),
        D(0),
    )
    hold = sum(
        (D(str(h["reserved_usd"])) for h in http if h["known_cost_usd"] is None), D(0)
    )
    require(
        spent == D(str(cost["known_cost_usd"]))
        and hold == D(str(cost["unsettled_holds_usd"]))
        and spent + hold <= D(str(plan["budget_usd"])),
        "Cost reconciliation",
    )
    for h in http:
        prior = D(str(h["prior_exposure_usd"]))
        reserve = D(str(h["reserved_usd"]))
        floor = D(str(h["closing_reserve_usd"]))
        require(
            prior + reserve + floor <= D(str(plan["budget_usd"])),
            "Worst-case admission",
        )
        if h["purpose"] == "model_inventory" or not h.get("usage"):
            continue
        u = h["usage"]
        band = h["billing_band"]
        if band:
            rates = proto("price_snapshot.json")[band]
            actual = (
                sum(
                    D(u[k]) * D(str(rates[r]))
                    for k, r in (
                        ("prompt_cache_hit_tokens", "hit"),
                        ("prompt_cache_miss_tokens", "miss"),
                        ("completion_tokens", "out"),
                    )
                )
                / 1000000
            )
            require(
                actual == D(str(h["known_cost_usd"])) and actual <= reserve,
                "Per-receipt tariffs",
            )
        require(
            u["prompt_cache_hit_tokens"] + u["prompt_cache_miss_tokens"]
            == u["prompt_tokens"]
            <= h["input_upper_tokens"]
            and u["completion_tokens"] <= h["output_upper_tokens"],
            "Token bounds",
        )
    for p in pairs:
        o, m = (p["arms"][a]["correct"] for a in ("O", "M"))
        label = (
            "unknown"
            if None in (o, m)
            else ("correct" if o else "incorrect")
            + "_to_"
            + ("correct" if m else "incorrect")
        )
        require(label == p["transition"], "Pair scoring")
        for arm, a in p["arms"].items():
            ev = [e for e in actions if (e["case"], e["arm"]) == (p["case"], arm)]
            require(
                len([e for e in ev if e["turn"] != "closing"])
                == a["decision_http_attempts"],
                "Decision-event coverage",
            )
            require(
                sum(len(e["actions"]) for e in ev)
                == a["search_attempts"]
                <= plan["search_per_arm"],
                "Actor searches",
            )
            require(
                sum(bool(e["checkpoint_seen"]) for e in ev) == a["checkpoint_seen"],
                "Actor checkpoint receipts",
            )
            require(
                all(
                    not e["checkpoint_seen"]
                    for e in ev
                    if arm == "O" or e["turn"] in (1, "closing")
                ),
                "Ineligible checkpoint",
            )
    require(
        sum(cost["transitions"].values()) == 3
        and all(
            cost["transitions"][k] == v
            for k, v in Counter(p["transition"] for p in pairs).items()
        ),
        "Transition totals",
    )
    state = json.loads(files["project_state.json"])
    require(
        state["previous_stage"] == json.loads(git("show", BASE + ":project_state.json"))
        and state["next_stage_authorized"] is False,
        "Historical state",
    )
    return {
        "local_real_replays": len(local),
        "calibration_searches": 3,
        "all_search_attempts": len(search),
        "model_http_attempts": len(http),
        "planned_pairs": len(pairs),
        "scored_pairs": cost["scored_pairs"],
        "events": len(actions),
        "known_usd": float(spent),
        "unsettled_usd": float(hold),
    }


def private_checks(files):
    protected = set()
    whole_queries = set()
    targets = set()
    for p in (ART / "experience").glob("*/*"):
        if p.is_file():
            protected.update(phrases(p.read_text(encoding="utf-8")))
    for q in read(PROTO / "local_plan.json")["queries"]:
        query = read(FD / "queries" / (q["id"] + ".json"))["query"]
        require(
            sha(query.encode()) == q["query_sha256"]
            and sha(canonical(read(FD / "prefixes" / (q["state"] + ".json"))))
            == q["prefix_hash"],
            "Original FD1 hashes",
        )
        whole_queries.add(query.casefold())
    from fd2_score import norm
    from fd2_upstream import evaluation

    private_judges = {
        (r.get("case"), r.get("arm")): r
        for r in rows("http")
        if r["purpose"] == "judge" and r.get("private_response_sha256")
    }
    for pair in lines(files["reports/fd2/paired_results.jsonl"]):
        case = pair["case"]
        gold = read(FD / "scoring" / (case + ".gold.json"))["target"]
        for arm, public in pair["arms"].items():
            if not public["scored"]:
                continue
            run_file = FD / "runs" / (case + "-" + arm + ".trajectory.json")
            run = read(run_file)
            grade = read(FD / "scoring" / (case + "-" + arm + ".judgment.json"))
            require(
                grade["trajectory_sha256"]
                == public["raw_run_sha256"]
                == sha(run_file.read_bytes()),
                "Scored trajectory digest",
            )
            final = run["final_text"]
            require(
                grade["answer_sha256"] == public["final_sha256"] == sha(final.encode()),
                "Final response digest",
            )
            require(
                grade["method"] == public["grading"]
                and grade["correct"] == public["correct"],
                "Scoring receipt",
            )
            extracted = evaluation("answer_extract").extract_exact_answer(final)
            if public["grading"] == "normalized_exact":
                require(
                    extracted is not None
                    and norm(extracted) == norm(gold)
                    and grade["correct"] is True,
                    "Official exact answer scoring",
                )
            elif public["grading"] == "isolated_BCP_grader":
                receipt = private_judges[(case, arm)]
                require(
                    receipt["start_utc"] >= run["end_utc"],
                    "Judging before a terminal output",
                )
                choice = read(FD / "http" / (receipt["id"] + ".response.json"))[
                    "choices"
                ][0]
                parsed = evaluation("judge").parse_judge_response(
                    choice["message"]["content"]
                )
                require(
                    choice["finish_reason"] != "length"
                    and not parsed["parse_error"]
                    and parsed["correct"] == public["correct"],
                    "Independent judge verdict",
                )
    source_docs = 0
    for s in read(PROTO / "sample_manifest.redacted.json")["cases"]:
        case = s["case"]
        target = (
            read(FD / "scoring" / (case + ".gold.json"))["target"].strip().casefold()
        )
        if len(target) > 3 and not target.isdecimal():
            targets.add(target)
        for model in ("o3", "gpt5"):
            t = read(FD.parent / "fd1/timelines" / (case + "-" + model + ".json"))
            protected.update(phrases(t["question"]))
            for c in t["calls"]:
                if len(c["arguments"]["query"].split()) >= 4:
                    whole_queries.add(c["arguments"]["query"].casefold())
                for d in c["docs"]:
                    protected.update(phrases(d["text"]))
    for r in rows("search"):
        if r["status"] != "ok":
            continue
        p = FD / "retrievals" / (r["id"] + ".json")
        raw = read(p)
        require(
            visible_docs(raw["tool_str"]) == docs_from(raw["wire"]) == raw["docs"],
            "Wire and visible docs differ",
        )
        require(
            sha(raw["tool_str"].encode()) == r["visible_sha256"]
            and sha(raw["query"].encode()) == r["query_sha256"]
            and [sha(d["snippet"].encode()) for d in raw["docs"]] == r["windows"],
            "Ranked private SHA audit",
        )
        whole_queries.add(raw["query"].casefold())
        source_docs += len(raw["docs"])
        for d in raw["docs"]:
            protected.update(phrases(d["snippet"]))
    reminder = (PROTO / "frozen_checkpoint.txt").read_text(encoding="utf-8").strip()
    for r in rows("http"):
        if not r.get("billable_generation"):
            continue
        req = FD / "http" / (r["id"] + ".request.json")
        require(sha(req.read_bytes()) == r["request_sha256"], "HTTP request differs")
        p = read(req)
        if r.get("private_response_sha256"):
            res = FD / "http" / (r["id"] + ".response.json")
            require(
                sha(res.read_bytes()) == r["private_response_sha256"],
                "HTTP response differs",
            )
            response = read(res)
            for c in response.get("choices", []):
                m = c.get("message") or {}
                protected.update(phrases(m.get("reasoning_content") or ""))
        require(
            p["thinking"] == {"type": "enabled"}
            and p["reasoning_effort"] == "low"
            and p["top_p"] == 0.95,
            "Provider settings",
        )
        if r["purpose"] in ("actor", "terminal"):
            from importlib.util import module_from_spec, spec_from_file_location

            spec = spec_from_file_location(
                "fd2_audit_render",
                ROOT / "vendor/finder/src/search_ttl/agent/prompts.py",
            )
            mod = module_from_spec(spec)
            spec.loader.exec_module(mod)
            case = r["case"]
            arm = r["arm"]
            question = read(FD / "runs" / (case + ".input.json"))["question"]
            require(
                p["messages"][:2]
                == [
                    {
                        "role": "system",
                        "content": mod.render_system_prompt(
                            (ART / "experience/deepseek/finder.md").read_text(
                                encoding="utf8"
                            )
                        ),
                    },
                    {
                        "role": "user",
                        "content": mod.render_user_prompt(question, template="bcp"),
                    },
                ],
                "Model received nonofficial initial context",
            )
            loc = [
                i
                for i, m in enumerate(p["messages"])
                if m["role"] == "user" and m["content"] == reminder
            ]
            require(
                loc == ([len(p["messages"]) - 1] if r["checkpoint_seen"] else []),
                "Transient reminder accumulation",
            )
            if loc:
                require(
                    arm == "M" and p["messages"][-2]["role"] == "tool",
                    "Reminder timing",
                )
            visible = {
                t["visible_sha256"]
                for t in rows("search")
                if t.get("case") == case
                and t.get("arm") == arm
                and t["status"] == "ok"
                and t["finished_utc"] <= r["start_utc"]
            }
            for m in p["messages"]:
                if m["role"] == "tool" and not m["content"].startswith(
                    "(search budget exhausted"
                ):
                    require(
                        sha(m["content"].encode()) in visible,
                        "Unexpected text presented as retrieval",
                    )
                if m["role"] == "assistant" and m.get("tool_calls"):
                    require(
                        "reasoning_content" in m
                        and all(t.get("id") for t in m["tool_calls"]),
                        "Lost tool-call continuity",
                    )
        if r["purpose"] == "judge":
            case = r["case"]
            arm = r["arm"]
            run = read(FD / "runs" / (case + "-" + arm + ".trajectory.json"))
            q = read(FD / "runs" / (case + ".input.json"))["question"]
            gold = read(FD / "scoring" / (case + ".gold.json"))["target"]
            require(
                p["messages"]
                == [
                    {
                        "role": "user",
                        "content": evaluation("judge").render_grader_prompt(
                            question=q, response=run["final_text"], correct_answer=gold
                        ),
                    }
                ]
                and "tools" not in p,
                "Unisolated grading prompt",
            )
    key = (ROOT / "api.txt").read_bytes().strip()
    for name, data in files.items():
        t = data.decode("utf-8-sig").casefold()
        require(not key or key not in data, "Credential in " + name)
        require(
            not any(h in protected for h in phrases(t)),
            "Protected 12-word source passage in " + name,
        )
        require(
            not any(q and q in t for q in whole_queries),
            "Complete search string in " + name,
        )
        require(
            not any(
                re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", t) for a in targets
            ),
            "Reference answer in " + name,
        )
    original = ROOT / "FINDER_FD2_LIVE_INTERVENTION_GUIDE.md"
    require(original.read_bytes() == files[GUIDE], "Original guide bytes differ")
    vendor = ROOT / "vendor/finder"
    revision = read(PROTO / "sources.lock.json")["finder_code"]["revision"]
    head = subprocess.check_output(
        ["git", "-C", str(vendor), "rev-parse", "HEAD"], text=True
    ).strip()
    require(head == revision, "FINDER checkout revision differs")
    manual = ART / "experience/deepseek/finder.md"
    require(
        sha(manual.read_bytes())
        == read(PROTO / "config.redacted.json")["manual"]["sha256"],
        "Original manual hash differs",
    )
    for p in ("fd2_environment.patch", "fd2_checkpoint.patch"):
        patch_bytes = files["patches/" + p]
        paths = [
            n.decode()
            for n in re.findall(rb"^diff --git a/[^ ]+ b/([^\r\n]+)", patch_bytes, re.M)
        ]
        deployed = subprocess.check_output(
            ["git", "-C", str(vendor), "diff", "--no-color", "HEAD", "--", *paths],
            stderr=subprocess.DEVNULL,
        )
        require(
            paths and deployed.splitlines() == patch_bytes.splitlines(),
            "Actual deployed source differs: " + p,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(ROOT / ".local/upstream/finder"),
                "apply",
                "--check",
                str(ROOT / "patches" / p),
            ],
            check=True,
        )
    return {
        "actual_ranked_windows_validated": source_docs,
        "provider_wire_receipts_verified": True,
        "protected_content_scan": "passed",
        "original_guide_and_patches_verified": True,
    }


def remote(commit, manifest):
    import requests

    require(bool(re.fullmatch(r"[a-f0-9]{40}", commit)), "Full commit required")
    repo = "ChenKaichen-SCUT/Experience-Learning"
    q = requests.get(
        "https://api.github.com/repos/" + repo + "/git/ref/heads/main",
        params={"fd2": commit},
        timeout=(8, 20),
    )
    q.raise_for_status()
    require(q.json()["object"]["sha"] == commit, "Remote main differs")
    t = requests.get(
        "https://codeload.github.com/" + repo + "/tar.gz/" + commit, timeout=(8, 45)
    )
    t.raise_for_status()
    with tarfile.open(fileobj=io.BytesIO(t.content), mode="r:gz") as tar:
        prefix = tar.getnames()[0].rstrip("/") + "/"
        for n, meta in manifest["files"].items():
            require(
                sha(tar.extractfile(prefix + n).read()) == meta["sha256"],
                "Remote file differs: " + n,
            )
        require(
            sha(tar.extractfile(prefix + MANIFEST).read())
            == sha((ROOT / MANIFEST).read_bytes()),
            "Remote manifest differs",
        )
    print("Verified remote main and archive", commit, len(manifest["files"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write-manifest", action="store_true")
    p.add_argument("--public-only", action="store_true")
    p.add_argument("--staged", action="store_true")
    p.add_argument("--remote")
    args = p.parse_args()
    files = {
        n: (git("show", ":" + n) if args.staged else (ROOT / n).read_bytes())
        for n in sorted(FILES)
    }
    material = dict(files)
    if args.staged:
        material[MANIFEST] = git("show", ":" + MANIFEST)
        changed = {
            n
            for n in git("diff", "--cached", "--name-only", "-z", BASE)
            .decode()
            .split("\0")
            if n
        }
        require(
            changed == FILES | {MANIFEST},
            "Unexpected diff from FD1: " + str(changed ^ (FILES | {MANIFEST})),
        )
        for commit in git("rev-list", BASE + "..HEAD", text=True).splitlines():
            for n in (
                git(
                    "diff-tree",
                    "--no-commit-id",
                    "--name-only",
                    "--diff-filter=AM",
                    "-r",
                    "-z",
                    commit,
                )
                .decode()
                .split("\0")
            ):
                if not n:
                    continue
                require(n in FILES | {MANIFEST}, "Unexpected historical file: " + n)
                material[n + "@" + commit[:9]] = git("show", commit + ":" + n)
        for n in (
            "api.txt",
            ".env",
            ".local/fd2/http/anything.json",
            "vendor/finder/LICENSE",
            "weights.safetensors",
            "data.pkl",
        ):
            require(
                subprocess.run(
                    ["git", "-C", str(ROOT), "check-ignore", "-q", "--", n]
                ).returncode
                == 0,
                "Private path is not ignored",
            )
    for n, data in material.items():
        require(
            not SECRET.search(data) and not CANARY.search(data),
            "Credential or canary in " + n,
        )
    public = public_checks(files)
    private = private_checks(material) if not args.public_only else None
    idx = file_index(files)
    if args.write_manifest:
        require(
            private is not None and not args.staged,
            "Create manifest from private evidence first",
        )
        dump(
            ROOT / MANIFEST,
            {
                "algorithm": "SHA-256",
                "scope": "FD2 release changes except this manifest",
                "fd1_base": BASE,
                "protocol_freeze": git("rev-parse", "d2c0a00", text=True).strip(),
                "time_amendment": git("rev-parse", "176c2f4", text=True).strip(),
                "blind_review_freeze": git("rev-parse", "778e132", text=True).strip(),
                "intervention_freeze": git("rev-parse", "6ad7b86", text=True).strip(),
                "public_checks": public,
                "private_checks": private,
                "files": idx,
            },
        )
    manifest = (
        json.loads(git("show", ":" + MANIFEST))
        if args.staged
        else read(ROOT / MANIFEST)
    )
    require(
        manifest["files"] == idx and manifest["public_checks"] == public,
        "Manifest differs",
    )
    if args.remote:
        remote(args.remote, manifest)
    print("FD2 checks passed", json.dumps(public))


if __name__ == "__main__":
    main()
