"""Reconcile public receipts, wire provenance, unchanged FD2 and GitHub archive bytes."""

import argparse
import io
import json
import re
import tarfile
from collections import Counter
from decimal import Decimal as D

from common import ART, ROOT, canonical, dump, read, sha
from fd1_verify import file_index, git, require
from fd2_retrieve import docs_from, visible_docs
from fd2_upstream import evaluation
from fd3_paths import BASE, FD, P, epoch
from verify_release import CANARY, SECRET, phrases

GUIDE = "docs/FINDER_FD3_REAL_TRAJECTORY_REPAIR_GUIDE.md"
MANIFEST = "reports/fd3/manifest.json"
FILES = {
    ".gitignore",
    ".gitattributes",
    "README.md",
    "project_state.json",
    GUIDE,
    "tests/test_fd3.py",
    "tests/test_fd3_agent.py",
}
FILES.update(
    "scripts/" + n + ".py"
    for n in "fd3 fd3_collect fd3_control fd3_http fd3_inspect fd3_paths fd3_repair fd3_report fd3_resume fd3_retrieve fd3_run fd3_sample fd3_score fd3_service fd3_setup fd3_verify".split()
)
FILES.update(
    "protocol/fd3/" + n
    for n in "plan.json sources.lock.json price_snapshot.json config.redacted.json sample_manifest.redacted.json inspection_rules.md first_pass.json case_reviews.json eligibility.json repair_plan.json local_findings.json".split()
)
FILES.update(
    "reports/fd3/" + n
    for n in "summary.md qualitative_cases.md research_candidates.md README.md baseline_results.jsonl decision_events.redacted.jsonl behavior_counts.csv repair_eligibility.jsonl local_query_comparison.jsonl repair_pairs.jsonl calls.redacted.jsonl search_calls.redacted.jsonl cost_summary.json retriever_preflight.json engineering_checks.json".split()
)


def pub(files):
    get = lambda n: json.loads(files[n])
    entries = lambda n: [
        json.loads(l) for l in files["reports/fd3/" + n].splitlines() if l.strip()
    ]
    plan = get("protocol/fd3/plan.json")
    queue = get("protocol/fd3/sample_manifest.redacted.json")["cases"]
    result = entries("baseline_results.jsonl")
    pairs = entries("repair_pairs.jsonl")
    calls = entries("calls.redacted.jsonl")
    search = entries("search_calls.redacted.jsonl")
    s = get("reports/fd3/cost_summary.json")
    pre = get("reports/fd3/retriever_preflight.json")
    require(
        [r["case"] for r in result] == [x["case"] for x in queue]
        and len(set(q["qid_sha256"] for q in queue)) == len(queue) == 8,
        "Frozen denominator",
    )
    require(
        plan["search_per_arm"] == plan["decisions_per_arm"] == 50,
        "Official per-task limits",
    )
    require(
        all(
            x["ranks_equal"]
            and x["windows_equal"]
            and x["max_score_difference"] <= 1e-5
            for x in pre["calibration"]
        )
        and pre["actual_service"]["coverage_equal"]
        and pre["actual_service"]["index_rows"] == 100195,
        "Offline model and live calibration",
    )
    require(
        len(pre["calibration"]) == 3
        and pre["calibration"][0]["docs_sha256"]
        == pre["calibration"][2]["docs_sha256"],
        "Repeat calibration",
    )
    require(
        len(calls) == s["model_http_attempts"] <= 470
        and len(search) == s["search_attempts"] <= 470,
        "Attempts",
    )
    require(
        len({r["id"] for r in calls + search}) == len(calls + search), "Duplicate ID"
    )
    sec = s["phases_utc"]
    for h in calls + search:
        ph = h["phase"]
        deadline = plan["setup_deadline_utc"] if ph == "0" else sec[ph]["deadline"]
        require(
            epoch(h["start_utc"]) < epoch(deadline)
            and epoch(h["start_utc"]) < epoch(plan["experiment_cutoff_utc"]),
            "Attempt admitted after cutoff",
        )
    pc = get("protocol/fd3/price_snapshot.json")
    for h in calls:
        reserve = D(str(h["reserved_usd"]))
        floor = D(str(h["closing_reserve_usd"]))
        account = h["account"]
        require(
            D(str(h["prior_exposure_usd"])) + reserve + floor <= 1
            and D(str(h["prior_phase_exposure_usd"])) + reserve + floor
            <= D(str(plan["phase_caps"][account])),
            "Worst-case gate",
        )
        if h.get("billing_band"):
            rates = pc[h["billing_band"]]
            u = h["usage"]
            money = (
                sum(
                    D(u[k]) * D(str(rates[t]))
                    for k, t in (
                        ("prompt_cache_hit_tokens", "hit"),
                        ("prompt_cache_miss_tokens", "miss"),
                        ("completion_tokens", "out"),
                    )
                )
                / 1000000
            )
            require(
                money == D(str(h["known_cost_usd"])) <= reserve
                and u["prompt_tokens"] <= h["input_upper_tokens"]
                and u["completion_tokens"] <= h["output_upper_tokens"],
                "Token billing",
            )
    known = sum(
        (
            D(str(h["known_cost_usd"]))
            for h in calls
            if h.get("known_cost_usd") is not None
        ),
        D(0),
    )
    holds = sum(
        (D(str(h["reserved_usd"])) for h in calls if h.get("known_cost_usd") is None),
        D(0),
    )
    require(
        known == D(str(s["known_usd"]))
        and holds == D(str(s["unsettled_reservations_usd"])),
        "Unreconciled expense",
    )
    counts = Counter(r["result"] for r in result)
    require(
        all(counts[k] == v for k, v in s["baseline_counts"].items()),
        "First-run result counts",
    )
    repair = get("protocol/fd3/repair_plan.json")
    require(
        [x["case"] for x in repair["cases"]] == [r["case"] for r in pairs]
        and sum(r["role"] == "failure" for r in pairs) <= 2
        and sum(r["role"] == "success_control" for r in pairs) <= 1,
        "Repair denominator",
    )
    for r in result:
        require(
            r["decisions"] <= 50
            and r["search_attempts"] <= 50
            and r["forced_finals"] <= 1,
            "First-run configuration",
        )
        if r["end_reason"] in ("output_truncated", "global_cutoff", "infra"):
            require(r["result"] == "unknown", "Infrastructure called a wrong answer")
    for p in pairs:
        o, m = (p["arms"][a]["result"] for a in ("R0", "R1"))
        valid = all(x in ("correct", "incorrect") for x in (o, m))
        require(
            p["transition"] == (o + "_to_" + m if valid else "unknown"),
            "Paired outcome",
        )
        for a, r in p["arms"].items():
            require(
                r["decisions"]
                <= p["new_decision_cap_each"]
                == min(4, 50 - p["used_decisions"])
                and r["search_attempts"]
                <= p["new_search_cap_each"]
                == min(4, 50 - p["used_searches"]),
                "Equal remaining budgets",
            )
    rids = {r["run"] for r in result} | {
        p["case"] + "-" + a for p in pairs for a in ("R0", "R1")
    }
    require(
        all(
            h["case"] + "-" + h["arm"] in rids
            for h in calls
            if h["purpose"] in ("actor", "terminal", "judge")
        ),
        "Unregistered case",
    )
    state = get("project_state.json")
    require(
        state["previous_stage"] == json.loads(git("show", BASE + ":project_state.json"))
        and state["next_stage_authorized"] is False,
        "FD2 state preservation",
    )
    return {
        "planned": len(queue),
        "baseline": s["baseline_counts"],
        "paired": s["valid_local_pairs"],
        "real_search": len(search),
        "model_http": len(calls),
        "usd": float(known),
        "holds": float(holds),
    }


def private(files):
    import importlib.util

    from fd2_upstream import VENDOR
    from fd3_control import rows
    from fd3_http import search_schema
    from fd3_score import norm

    system = importlib.util.spec_from_file_location(
        "fd3_audit_prompts", VENDOR / "src/search_ttl/agent/prompts.py"
    )
    prompts = importlib.util.module_from_spec(system)
    system.loader.exec_module(prompts)
    manual = (ART / "experience/deepseek/finder.md").read_text(encoding="utf8")
    protected = set(phrases(manual))
    queries = set()
    targets = set()
    qtexts = []
    searches = rows("search")
    http = rows("http")
    repair_path = P / "repair_plan.json"
    repair = read(repair_path) if repair_path.is_file() else {"cases": []}
    refs = {x["case"]: x for x in repair["cases"]}
    for item in read(FD / "sample_private.json"):
        case = item["case"]
        question = read(FD / "runs" / (case + ".input.json"))["question"]
        gold = read(FD / "scoring" / (case + ".gold.json"))["target"].strip()
        qtexts.append(question.casefold())
        protected.update(phrases(question))
        if len(gold) > 2 and not gold.isdecimal():
            targets.add(gold.casefold())
    sources = {}
    nwindows = 0
    for s in searches:
        if s["status"] != "ok":
            continue
        x = read(FD / "retrievals" / (s["id"] + ".json"))
        require(
            docs_from(x["wire"]) == visible_docs(x["tool_str"]) == x["docs"]
            and sha(x["tool_str"].encode()) == s["visible_sha256"]
            and sha(x["query"].encode()) == s["query_sha256"],
            "Real search bytes",
        )
        require(
            s["windows"] == [sha(d["snippet"].encode()) for d in x["docs"]],
            "Window order",
        )
        queries.add(x["query"].strip().casefold())
        nwindows += len(x["docs"])
        for d in x["docs"]:
            protected.update(phrases(d["snippet"]))
        sources[s["id"]] = x
    require(
        json.loads(files["protocol/fd3/config.redacted.json"])["fd2_checkpoint"] == "",
        "FD2 reminder must be disabled",
    )

    def clean(m):
        return {
            k: m[k]
            for k in ("role", "content", "tool_calls", "reasoning_content")
            if k in m
        }

    outputs = {}
    for h in http:
        if not h.get("billable_generation"):
            continue
        ident = h["id"]
        req = FD / "http" / (ident + ".request.json")
        res = FD / "http" / (ident + ".response.json")
        require(sha(req.read_bytes()) == h["request_sha256"], "Request hash")
        if h.get("private_response_sha256"):
            require(
                sha(res.read_bytes()) == h["private_response_sha256"], "Response hash"
            )
            for c in read(res).get("choices", []):
                m = c.get("message") or {}
                protected.update(phrases(m.get("reasoning_content") or ""))
                if h["purpose"] in ("terminal", "actor"):
                    outputs[ident] = sha(canonical(clean(m)))
        p = read(req)
        case = h.get("case")
        arm = h.get("arm")
        if h["purpose"] in ("actor", "terminal", "judge"):
            require(
                p["model"] == "deepseek-flash"
                and p["thinking"] == {"type": "enabled"}
                and p["reasoning_effort"] == "low"
                and p["top_p"] == 0.95,
                "Uniform model configuration",
            )
        if h["purpose"] in ("actor", "terminal"):
            question = read(FD / "runs" / (case + ".input.json"))["question"]
            wire = p["messages"]
            require(
                wire[:2]
                == [
                    {"role": "system", "content": prompts.render_system_prompt(manual)},
                    {
                        "role": "user",
                        "content": prompts.render_user_prompt(question, template="bcp"),
                    },
                ],
                "Question/manual contamination",
            )
            require(
                (
                    p.get("tools") == [search_schema()]
                    if h["purpose"] == "actor"
                    else "tools" not in p
                )
                and p["max_tokens"] == 8192,
                "Original tool and output budget",
            )
            base = []
            if arm in ("R0", "R1"):
                base = read(
                    FD / "http" / (refs[case]["decision_id"] + ".request.json")
                )["messages"]
                require(
                    wire[: len(base)] == base
                    and sha(canonical(base)) == refs[case]["prefix_sha256"],
                    "Branch prefix",
                )
                seen = arm == "R1" and h["purpose"] == "actor" and h["turn"] == 1
                loc = [
                    j
                    for j, m in enumerate(wire)
                    if m["role"] == "user" and m["content"] == repair["instruction"]
                ]
                require(
                    loc == ([len(base)] if seen else [])
                    and (not h.get("checkpoint_seen") or seen),
                    "One-shot branch guidance",
                )
                if h["purpose"] == "actor" and h["turn"] == 1:
                    require(
                        len(wire) == len(base) + int(seen), "Additional branch input"
                    )
            elif h["purpose"] == "actor":
                require(not h["checkpoint_seen"], "Original run had a reminder")
            permitted = {
                outputs[r["id"]]
                for r in http
                if r.get("case") == case
                and r.get("arm") == arm
                and r["purpose"] == "actor"
                and r["id"] != ident
                and r["id"] in outputs
                and r["finished_utc"] <= h["start_utc"]
            }
            visible = {
                (sources[s["id"]]["query"], s["visible_sha256"])
                for s in searches
                if s.get("case") == case
                and s.get("arm") == arm
                and s["status"] == "ok"
                and s["finished_utc"] <= h["start_utc"]
            }
            ids = {}
            for m in wire[len(base) if base else 2 :]:
                if m["role"] == "assistant":
                    require(
                        sha(canonical(clean(m))) in permitted,
                        "Foreign assistant message",
                    )
                    for c in m.get("tool_calls") or []:
                        ids[c["id"]] = json.loads(c["function"]["arguments"]).get(
                            "query"
                        )
                if m["role"] == "tool":
                    require(m["tool_call_id"] in ids, "Unmatched tool call")
                    if not m["content"].startswith(
                        ("(search budget exhausted", "[tool_error]", "ERROR:")
                    ):
                        require(
                            (ids[m["tool_call_id"]], sha(m["content"].encode()))
                            in visible,
                            "Future/foreign retrieval",
                        )
                if m["role"] == "user":
                    require(
                        m["content"]
                        in (
                            repair.get("instruction"),
                            "The search and decision budget is exhausted. Using only the material already visible, give your final answer now in the original format. No further searches are available.",
                        )
                        or m["content"].startswith(
                            "You produced no visible output and made no tool call."
                        ),
                        "Unexpected human advice",
                    )
        if h["purpose"] == "judge":
            q = read(FD / "runs" / (case + ".input.json"))["question"]
            g = read(FD / "scoring" / (case + ".gold.json"))["target"]
            run = read(FD / "runs" / (case + "-" + arm + ".trajectory.json"))
            require(
                h["start_utc"] >= run["end_utc"]
                and p["messages"]
                == [
                    {
                        "role": "user",
                        "content": evaluation("judge").render_grader_prompt(
                            question=q, correct_answer=g, response=run["final_text"]
                        ),
                    }
                ]
                and "tools" not in p,
                "Grading isolation",
            )
    for path in (FD / "runs").glob("*.trajectory.json"):
        run = read(path)
        case = run["case"]
        arm = run["arm"]
        g = optional_grade(FD / "scoring" / (run["rid"] + ".judgment.json"))
        if not g:
            continue
        require(
            g["trajectory_sha256"] == sha(path.read_bytes()),
            "Evidence chain to original trajectory",
        )
        if g["method"] == "normalized_exact":
            candidate = evaluation("answer_extract").extract_exact_answer(
                run["final_text"]
            )
            reference = read(FD / "scoring" / (case + ".gold.json"))["target"]
            require(
                norm(candidate) == norm(reference) and g["correct"] is True,
                "Incorrect exact grade",
            )
        if g["method"] == "isolated_BCP_grader":
            choice = read(FD / "http" / ("grade-" + run["rid"] + ".response.json"))[
                "choices"
            ][0]
            require(
                evaluation("judge").parse_judge_response(choice["message"]["content"])[
                    "correct"
                ]
                == g["correct"],
                "Judge result mismatch",
            )

    def check_locators(value):
        if isinstance(value, list):
            for item in value:
                check_locators(item)
        if isinstance(value, dict):
            if all(
                k in value
                for k in ("receipt", "rank", "window_sha256", "byte_range_utf8")
            ):
                raw = sources[value["receipt"]]["docs"][value["rank"] - 1][
                    "snippet"
                ].encode()
                a, b = value["byte_range_utf8"]
                require(
                    sha(raw) == value["window_sha256"] and 0 <= a < b <= len(raw),
                    "Invalid cited visible byte range",
                )
                raw[a:b].decode("utf8")
            for item in value.values():
                check_locators(item)

    for note in ("first_pass.json", "case_reviews.json", "local_findings.json"):
        if (P / note).is_file():
            check_locators(read(P / note))
    key = (ROOT / "api.txt").read_bytes().strip()
    for name, raw in files.items():
        t = raw.decode("utf-8-sig").casefold()
        require(
            key not in raw and not SECRET.search(raw) and not CANARY.search(raw),
            "Credential/canary " + name,
        )
        require(
            not any(h in protected for h in phrases(t)),
            "Protected source passage " + name,
        )
        require(
            not any(q in t for q in queries | set(qtexts) if q),
            "Raw question or query " + name,
        )
        require(
            not any(
                re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", t) for a in targets
            ),
            "Raw reference answer " + name,
        )
    require(
        (ROOT / "FINDER_FD3_REAL_TRAJECTORY_REPAIR_GUIDE.md").read_bytes()
        == files[GUIDE],
        "Guide bytes",
    )
    return {
        "ranked_windows": nwindows,
        "wire_and_grading": True,
        "private_data_scan": True,
    }


def optional_grade(p):
    return read(p) if p.is_file() else None


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--write-manifest", action="store_true")
    a.add_argument("--staged", action="store_true")
    a.add_argument("--public-only", action="store_true")
    a.add_argument("--remote")
    args = a.parse_args()
    files = {
        n: git("show", ":" + n) if args.staged else (ROOT / n).read_bytes()
        for n in sorted(FILES)
    }
    material = dict(files)
    if args.staged:
        names = set(
            git("diff", "--cached", "--name-only", "-z", BASE).decode().split("\0")
        ) - {""}
        require(
            names == FILES | {MANIFEST},
            "FD3 release boundaries " + str(names ^ (FILES | {MANIFEST})),
        )
        material[MANIFEST] = git("show", ":" + MANIFEST)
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
                if n:
                    require(n in FILES | {MANIFEST}, "Unexpected historical path " + n)
                    material[n + "@" + commit[:9]] = git("show", commit + ":" + n)
        tracked = git("ls-files", "-z").decode().split("\0")
        require(
            not any(
                r.startswith((".local/", "vendor/", ".env", "api.txt")) for r in tracked
            ),
            "Private data tracked",
        )
    public = pub(files)
    idx = file_index(files)
    audit = None if args.public_only else private(material)
    if args.write_manifest:
        require(audit is not None and not args.staged, "Private receipts first")
        dump(
            ROOT / MANIFEST,
            {
                "algorithm": "SHA-256",
                "base": BASE,
                "scope": "FD3 release changes apart from this manifest",
                "files": idx,
                "public_checks": public,
                "private_checks": audit,
                "selection_freeze": "00c5137",
                "collection_recovery": "4727200",
                "evidence": "reports/fd3/decision_events.redacted.jsonl",
            },
        )
    man = (
        json.loads(git("show", ":" + MANIFEST))
        if args.staged
        else read(ROOT / MANIFEST)
    )
    require(man["files"] == idx and man["public_checks"] == public, "Manifest mismatch")
    if args.remote:
        import requests

        c = args.remote
        require(re.fullmatch("[a-f0-9]{40}", c), "Full commit required")
        repo = "ChenKaichen-SCUT/Experience-Learning"
        r = requests.get(
            "https://api.github.com/repos/" + repo + "/git/ref/heads/main",
            params={"fd3": c},
            timeout=15,
        )
        r.raise_for_status()
        require(r.json()["object"]["sha"] == c, "Remote main mismatch")
        r = requests.get(
            "https://codeload.github.com/" + repo + "/tar.gz/" + c, timeout=35
        )
        r.raise_for_status()
        with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
            prefix = tar.getnames()[0].rstrip("/") + "/"
            for n, g in {
                **idx,
                MANIFEST: {"sha256": sha((ROOT / MANIFEST).read_bytes())},
            }.items():
                require(
                    sha(tar.extractfile(prefix + n).read()) == g["sha256"],
                    "Remote bytes differ " + n,
                )
        print("Remote archive and main verified", c, len(idx) + 1)
    print("FD3 verified", public)


if __name__ == "__main__":
    main()
