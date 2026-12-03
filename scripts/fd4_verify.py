"""Check release bytes and reconstruct each actor request from its own authentic prefix and receipts."""

import argparse
import io
import json
import re
import subprocess
import tarfile
from collections import Counter
from decimal import Decimal as D

from common import ART, ROOT, canonical, dump, read, sha
from fd2_upstream import evaluation
from fd3_run import CLOSE, wire_messages
from fd4_control import rows
from fd4_history import get_boundary, history
from fd4_http import search_schema
from fd4_paths import FD, HIST, OLD, REPORT, P, epoch, iso
from fd4_report import PAIR_ORDER, arm, transition
from fd4_retrieve import docs_from, visible_docs
from fd4_tools import READ, controller_message, page_of, reader
from verify_release import CANARY, SECRET, phrases

BASE = "100abda21181d2b0bf63d16f61368309cec31f8a"
GUIDE = "docs/FINDER_FD4_TWO_DIAGNOSTICS_GUIDE.md"
MANIFEST = "reports/fd4/manifest.json"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def expect(condition, label):
    if not condition:
        raise ValueError(label)


def files():
    names = {".gitattributes", ".gitignore", "README.md", "project_state.json", GUIDE}
    for pattern in (
        "scripts/fd4*.py",
        "tests/test_fd4*.py",
        "protocol/fd4/*",
        "reports/fd4/*",
    ):
        names.update(
            p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern) if p.is_file()
        )
    return names - {MANIFEST}


def validate_finances(ledger):
    p = read(P / "plan.json")
    rates = read(P / "price_snapshot.json")
    http = [r for r in ledger if r["kind"] == "http"]
    totals = Counter()
    seen = set()
    for r in ledger:
        expect(
            r["id"] not in seen and r["status"] == "ok",
            "duplicate or unresolved attempt",
        )
        seen.add(r["id"])
        expect(
            epoch(p["start_utc"])
            <= epoch(r["start_utc"])
            <= epoch(r["finished_utc"])
            <= epoch(p["experiment_cutoff_utc"]),
            "scheduling clock",
        )
        if r["kind"] != "http":
            continue
        floor = D(str(r["closing_reserve_usd"]))
        reserve = D(str(r["reserved_usd"]))
        expect(
            D(str(r["prior_exposure_usd"])) + reserve + floor
            <= D(str(p["budget_usd"])),
            "total admission",
        )
        expect(
            D(str(r["prior_phase_exposure_usd"])) + reserve + floor
            <= D(str(p["phase_caps"][r["account"]])),
            "phase admission",
        )
        u = r["usage"]
        price = rates[r["billing_band"]]
        actual = (
            sum(
                D(u[k]) * D(str(price[t]))
                for k, t in (
                    ("prompt_cache_hit_tokens", "hit"),
                    ("prompt_cache_miss_tokens", "miss"),
                    ("completion_tokens", "out"),
                )
            )
            / 1000000
        )
        expect(actual == D(str(r["known_cost_usd"])) <= reserve, "usage billing")
        expect(
            u["prompt_tokens"] <= r["input_upper_tokens"]
            and u["completion_tokens"] <= r["output_upper_tokens"],
            "token bounds",
        )
        req = FD / "http" / (r["id"] + ".request.json")
        res = FD / "http" / (r["id"] + ".response.json")
        expect(
            sha(req.read_bytes()) == r["request_sha256"]
            and sha(res.read_bytes()) == r["private_response_sha256"],
            "HTTP wire receipt",
        )
        expect(
            r["provider_fingerprint"]
            == read(HIST / "system/provider.json")["fingerprint"],
            "same deployment",
        )
        totals[r["account"]] += actual
    cost = read(REPORT / "cost_summary.json")
    expect(len(http) == cost["provider_http"] <= p["http_cap"], "HTTP count")
    expect(
        sum(totals.values()) == D(str(cost["known_usd"]))
        and cost["unsettled_usd"] == 0,
        "account reconciliation",
    )
    for account, actual in totals.items():
        expect(actual == D(str(cost["accounts"][account])), "phase cost summary")
    for account, limit in p["tool_caps"].items():
        expect(
            sum(r["phase"] == account and r["kind"] != "http" for r in ledger) <= limit,
            "tool limit",
        )
    return len(http)


def inspect_tool(e, case, seen, ledger):
    id = e["id"]
    row = ledger[id]
    raw = read(FD / "retrievals" / (id + ".json"))
    expect(
        sha(raw["tool_str"].encode()) == row["visible_sha256"] == e["visible_sha256"],
        "tool receipt",
    )
    if row["kind"] == "search":
        expect(
            docs_from(raw["wire"]) == visible_docs(raw["tool_str"]) == raw["docs"],
            "intact top five",
        )
        expect(row["query_sha256"] == sha(raw["query"].encode()), "query hash")
        expect(
            row["windows"] == [sha(d["snippet"].encode()) for d in raw["docs"]],
            "search windows",
        )
        seen.update(str(d["docid"]) for d in raw["docs"])
        return {"query": raw["query"]}, raw["tool_str"]
    args = raw["arguments"]
    page = raw["result"]
    expect(
        row["arm"] in ("R", "P") and args["docid"] in seen and row["seen"],
        "cross-arm or unseen read",
    )
    corpus, tok = reader()
    source = corpus.get(args["docid"])
    text, more, chars, offsets, n = page_of(source, tok, args.get("page", 0))
    expect(
        page["text"] == text == source[chars[0] : chars[1]]
        and page["has_more"] == more,
        "authentic source page",
    )
    expect(
        row["page_tokens"] == n <= 4096
        and row["char_range"] == chars
        and row["source_token_range"] == offsets
        and sha(text.encode()) == row["content_sha256"],
        "read sizes and positions",
    )
    return args, raw["tool_str"]


def clean(message):
    return {
        k: message[k]
        for k in ("role", "content", "tool_calls", "reasoning_content")
        if k in message
    }


def check_arm(case, code, ledger):
    rid = case + "-" + code
    original, boundary = get_boundary(case)
    wire = wire_messages(boundary[0])
    original_count = len(wire)
    seen = set(boundary[3])
    path = FD / "runs" / (rid + ".trajectory.json")
    run = read(path)
    expect(
        run["base_prefix_sha256"] == original["prefix_sha256"]
        and run["turns"] <= run["decision_limit"],
        "frozen origin",
    )
    expect(
        run["searches"] + run["reads"] <= run["tool_limit"] and run["reads"] <= 2,
        "arm cap",
    )
    acts = run["tools"]
    expect(len(acts) == run["searches"] + run["reads"], "tool count")
    observations = []
    for e in [e for e in acts if e["purpose"] == "controller"]:
        args, output = inspect_tool(e, case, seen, ledger)
        observations.append(controller_message(e["name"], args, output))
        wire.append({"role": "user", "content": observations[-1]})
    expect(observations == run["controller_messages"], "controller provenance")
    if code.startswith("Q"):
        plan = read(
            P / ("relation_plan.json" if case == "T03" else "relation_control.json")
        )
        expect(
            len(observations) == 1
            and sha(args["query"].encode()) == plan[code.lower() + "_sha256"],
            "controlled query",
        )
        if code == "Q0" or case == "T03":
            old = (
                history(case)
                / "retrievals"
                / (
                    (plan["original_receipt"] if code == "Q0" else "T03-single-alt")
                    + ".json"
                )
            )
            expect(
                visible_docs(output) == read(old)["docs"],
                "live controller search versus sealed history",
            )
    model_ids = [
        r
        for r in ledger.values()
        if r.get("case") == case
        and r.get("arm") == code
        and r["kind"] == "http"
        and r["purpose"] != "judge"
    ]
    expect(
        sum(r["purpose"] == "actor" for r in model_ids) == run["turns"], "actor count"
    )
    used_ids = set()
    for r in model_ids:
        req = read(FD / "http" / (r["id"] + ".request.json"))
        end = r["purpose"] == "terminal"
        expected = wire + [{"role": "user", "content": CLOSE}] if end else wire
        expect(
            req["messages"] == expected
            and sha(canonical(expected[:original_count])) == original["prefix_sha256"],
            "own wire only " + r["id"],
        )
        expect(
            req.get("tools", [])
            == (
                []
                if end
                else [search_schema(), READ]
                if code in ("R", "P")
                else [search_schema()]
            ),
            "tool schemas",
        )
        expect(
            (
                req["model"],
                req["thinking"],
                req["top_p"],
                req["reasoning_effort"],
                req["max_tokens"],
            )
            == ("deepseek-flash", {"type": "enabled"}, 0.95, "low", 16384),
            "model configuration",
        )
        c = read(FD / "http" / (r["id"] + ".response.json"))["choices"][0]
        if end:
            expect(not c["message"].get("tool_calls"), "terminal tools")
            continue
        msg = clean(c["message"])
        wire.append(msg)
        candidates = [
            e for e in acts if e["purpose"] == "actor" and e["turn"] == r["turn"]
        ]
        calls = msg.get("tool_calls") or []
        for j, call in enumerate(calls):
            expect(call["id"] not in used_ids, "duplicate new tool ID")
            used_ids.add(call["id"])
            if j < len(candidates):
                e = candidates[j]
                args, output = inspect_tool(e, case, seen, ledger)
                expect(
                    call["function"]["name"] == e["name"]
                    and json.loads(call["function"]["arguments"]) == args,
                    "executed its own proposal",
                )
            else:
                expect(
                    run["searches"] + run["reads"] == run["tool_limit"],
                    "unexplained unexecuted action",
                )
                output = "(search budget exhausted; please answer with what you have.)"
            wire.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        expect(len(candidates) <= len(calls), "unrequested observations")
    judged = read(FD / "scoring" / (rid + ".judgment.json"))
    blind = read(FD / "review" / (rid + ".blind.json"))
    expect(judged["trajectory_sha256"] == sha(path.read_bytes()), "grade digest")
    if judged["method"] == "isolated_BCP_grader":
        r = ledger["grade-" + rid]
        gold = read(history(case) / "scoring" / (case + ".gold.json"))["target"]
        question = read(history(case) / "runs" / (case + ".input.json"))["question"]
        prompt = evaluation("judge").render_grader_prompt(
            question=question, response=run["final_text"], correct_answer=gold
        )
        actual = read(FD / "http" / (r["id"] + ".request.json"))
        expect(
            actual["messages"] == [{"role": "user", "content": prompt}]
            and "tools" not in actual,
            "isolated grading",
        )
        expect(blind["frozen_utc"] <= r["start_utc"], "support before grader")
    elif judged["method"] == "normalized_exact":
        from fd3_score import norm

        extracted = evaluation("answer_extract").extract_exact_answer(run["final_text"])
        gold = read(history(case) / "scoring" / (case + ".gold.json"))["target"]
        expect(
            norm(extracted) == norm(gold) and judged["correct"] is True, "exact grade"
        )
    return len(model_ids)


def protected_scan(material):
    private_words = set()
    queries = set()
    answers = set()
    questions = set()
    private_words.update(
        phrases((ART / "experience/deepseek/finder.md").read_text(encoding="utf8"))
    )
    from fd4_audit import ORDER

    for case in ORDER:
        root = history(case)
        q = read(root / "runs" / (case + ".input.json"))["question"].casefold()
        questions.add(q)
        private_words.update(phrases(q))
        gold = (
            read(root / "scoring" / (case + ".gold.json"))["target"].strip().casefold()
        )
        if len(gold) > 2:
            answers.add(gold)
    for root in (OLD, HIST, FD):
        for f in (root / "retrievals").glob("*.json"):
            x = read(f)
            if x.get("query"):
                queries.add(x["query"].casefold().strip())
            for doc in x.get("docs", []):
                private_words.update(phrases(doc["snippet"]))
            if "result" in x and isinstance(x["result"], dict):
                private_words.update(phrases(x["result"].get("text", "")))
    for f in (FD / "http").glob("*.response.json"):
        for c in read(f).get("choices", []):
            private_words.update(phrases(c["message"].get("reasoning_content") or ""))
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip().encode()
    # User-supplied guide and earlier public adapter code can independently contain standard API wording.
    public_source = set(phrases((ROOT / GUIDE).read_text(encoding="utf8")))
    for name in ("scripts/fd3_run.py", "scripts/fd3_http.py", "scripts/fd3_resume.py"):
        public_source.update(phrases(git("show", BASE + ":" + name).decode()))
    private_words -= public_source
    for n, data in material.items():
        expect(
            key not in data and not SECRET.search(data) and not CANARY.search(data),
            "credential scan " + n,
        )
        t = data.decode("utf-8-sig").casefold()
        expect(
            not any(q and q in t for q in queries | questions),
            "raw query/question " + n,
        )
        expect(
            not any(
                re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", t) for a in answers
            ),
            "raw target " + n,
        )
        expect(
            not any(h in private_words for h in phrases(t)), "protected passage " + n
        )
        expect(
            not re.search(r"[\"']docid[\"']\s*:\s*[\"']?\d{3,}", t),
            "raw numeric document ID " + n,
        )


def check_public_results(ledger):
    reports = {"D1": "visibility_pairs.jsonl", "D2": "relation_repair_pairs.jsonl"}
    published = {}
    for diagnostic, filename in reports.items():
        for line in (REPORT / filename).read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            expect(
                row["diagnostic"] == diagnostic and row["case"] not in published,
                "pair identity",
            )
            published[row["case"]] = row
    for case, a, b in PAIR_ORDER:
        row = published[case]
        origin = history(case)
        expect(
            row["baseline_correct"]
            == read(origin / "scoring" / (case + "-O.judgment.json"))["correct"],
            "historical baseline",
        )
        arms = {z: arm(case, z, ledger) for z in (a, b)}
        expect(arms == row["arms"], "arm-level results, costs and evidence")
        expect(
            row["transition"] == transition(arms[a]["correct"], arms[b]["correct"]),
            "paired grading",
        )
        expect(
            row["supported_rescue"]
            == (arms[a]["correct"] is False and arms[b]["supported_correct"]),
            "supported rescue",
        )
        expect(
            read(FD / "review" / (case + "-" + a + ".blind.json"))["frozen_utc"]
            < read(FD / "system/closed.json")["sealed_utc"],
            "sealed support",
        )
    expect(len(published) == len(PAIR_ORDER), "planned pairs")
    cov = read(REPORT / "review_coverage.json")
    historical = read(REPORT / "historical_coverage.json")
    expect(
        (historical["searches"], historical["returned_window_slots"]) == (217, 1085),
        "history denominator",
    )
    expect(
        cov["original_outcomes"] == {"correct": 7, "incorrect": 2, "unknown": 1}
        and cov["deep_read_states"] == 26,
        "review coverage",
    )
    for prior in historical["runs"]:
        data = read(FD / "review" / (prior["run"] + ".scan.json"))
        expect(
            sha(canonical(data)) == prior["private_scan_sha256"]
            and len(data) == prior["searches"],
            "historical scan fingerprint",
        )
    expected_states = [
        json.loads(line)
        for line in (REPORT / "relation_observations.redacted.jsonl")
        .read_text(encoding="utf8")
        .splitlines()
    ]
    for state in expected_states:
        root = history(state["qid_alias"])
        raw = read(root / "retrievals" / (state["query_id"] + ".json"))
        pos = state["source_window_locator"]
        expect(
            sha(raw["docs"][pos["rank"] - 1]["snippet"].encode())
            == pos["window_sha256"]
            and sha(raw["query"].encode()) == state["query_sha256"],
            "coded historical evidence",
        )


def verify(write_manifest=False, staged=False):
    ledger = {r["id"]: r for r in rows()}
    count = validate_finances(list(ledger.values()))
    check_public_results(list(ledger.values()))
    traced = sum(
        check_arm(case, code, ledger) for case, a, b in PAIR_ORDER for code in (a, b)
    )
    ready = read(REPORT / "retriever_preflight.json")
    expect(
        ready["large_files_downloaded"] == 0
        and ready["actual_service"]["coverage_equal"]
        and all(
            c["ranks_equal"]
            and c["windows_equal"]
            and c["max_score_difference"] <= 1e-5
            for c in ready["calibration"]
        ),
        "original retriever",
    )
    expect(
        read(FD / "system/closed.json") and (FD / "system/service_end.json").exists(),
        "service closure",
    )
    names = files()
    material = {
        n: (git("show", ":" + n) if staged else (ROOT / n).read_bytes()) for n in names
    }
    if staged:
        changed = set(
            git("diff", "--cached", "--name-only", BASE).decode().splitlines()
        )
        expect(
            changed == names | {MANIFEST},
            "release path boundary " + str(changed ^ (names | {MANIFEST})),
        )
        expect(
            not git("ls-files", "api.txt", ".local", "vendor"), "private paths in index"
        )
    expect(
        material[GUIDE] == (ROOT / "FINDER_FD4_TWO_DIAGNOSTICS_GUIDE.md").read_bytes(),
        "user guide bytes",
    )
    protected_scan(material)
    index = {
        n: {"sha256": sha(data), "bytes": len(data)}
        for n, data in sorted(material.items())
    }
    if write_manifest:
        dump(
            ROOT / MANIFEST,
            {
                "stage": "FD4",
                "base": BASE,
                "created_utc": iso(),
                "files": index,
                "provenance": "Original FD2/FD3 prefixes, new isolated SQLite ledger, actual model and tool receipts, locally recomputed official source pages and original grader. Private wire blobs retained locally.",
                "checks": {
                    "http": count,
                    "actor_or_terminal_wires": traced,
                    "tool_receipts": sum(r["kind"] != "http" for r in ledger.values()),
                    "same_prefix_isolation": True,
                    "private_scan": True,
                    "existing_stage_paths_unchanged": True,
                },
            },
        )
    else:
        manifest = (
            json.loads(git("show", ":" + MANIFEST)) if staged else read(ROOT / MANIFEST)
        )
        expect(manifest["files"] == index, "publication manifest")
    print(
        "Verified",
        len(index) + 1,
        "release files,",
        count,
        "HTTP receipts,",
        traced,
        "actor/terminal wires",
        flush=True,
    )


def remote(commit):
    import requests

    ref = git("ls-remote", "--heads", "origin", "main").decode().split()[0]
    expect(ref == commit, "remote main")
    url = (
        "https://codeload.github.com/ChenKaichen-SCUT/Experience-Learning/tar.gz/"
        + commit
    )
    response = requests.get(url, timeout=(6, 30))
    response.raise_for_status()
    with tarfile.open(fileobj=io.BytesIO(response.content), mode="r:gz") as archive:
        prefix = archive.getnames()[0].rstrip("/") + "/"
        release = read(ROOT / MANIFEST)["files"]
        expected = {n: x["sha256"] for n, x in release.items()}
        expected[MANIFEST] = sha((ROOT / MANIFEST).read_bytes())
        for n, h in expected.items():
            expect(
                sha(archive.extractfile(prefix + n).read()) == h, "remote bytes " + n
            )
    print("Remote main and", len(expected), "files verified", commit, iso())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--remote")
    opts = parser.parse_args()
    if opts.remote:
        remote(opts.remote)
    else:
        verify(opts.write_manifest, opts.staged)
