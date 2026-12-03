"""Freeze the three development cases, original FD1 queries, revisions, price and exposure limits."""

import json
import shutil
import subprocess
from datetime import UTC, datetime

import requests
from common import ART, BCP_REV, FINDER_REV, LOCAL, ROOT, canonical, dump, read, sha
from fd1_review import load_trace, prefix
from fd1_sources import verified_splits
from fd2_download import CUDA_WHEEL, metadata, selected

FD = LOCAL / "fd2"
PROTO = ROOT / "protocol/fd2"
REPORT = ROOT / "reports/fd2"
VENDOR = ROOT / "vendor/finder"
BASE = "714b3cc0ec83c41a0cee29a9fc40d17bc242e510"
T0 = "2026-12-03T07:35:02+00:00"


def utc():
    return datetime.now(UTC).isoformat()


def freeze():
    for d in (
        "queries",
        "prefixes",
        "retrievals",
        "runs",
        "scoring",
        "ledger",
        "system",
    ):
        (FD / d).mkdir(parents=True, exist_ok=True)
    PROTO.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    locked = read(ROOT / "protocol/fd1/sources.lock.json")
    splits = verified_splits()
    grade = read(LOCAL / "fd1/chosen.json")
    queue = [("V01", ["O", "M"]), ("V04", ["M", "O"]), ("V03", ["O", "M"])]
    sample = []
    for case, arms in queue:
        source = next(g for g in grade if g["case"] == case)
        assert source["qid"] in splits["validation"]
        run = load_trace(case + "-gpt5")
        assert run["qid"] == source["qid"]
        dump(
            FD / "runs" / (case + ".input.json"),
            {"case": case, "question": run["question"]},
        )
        dump(
            FD / "scoring" / (case + ".gold.json"),
            {"qid": source["qid"], "target": source["scores"]["gpt5"]["target"]},
        )
        sample.append(
            {
                "case": case,
                "order": arms,
                "question_sha256": sha(run["question"].encode()),
                "from": "FD1 val100",
                "planned_trajectories": 2,
            }
        )
    dump(
        PROTO / "sample_manifest.redacted.json",
        {
            "cases": sample,
            "fourth_case": False,
            "qid_order_hash": sha(
                canonical(
                    [next(g["qid"] for g in grade if g["case"] == c) for c, _ in queue]
                )
            ),
        },
    )
    probes = [
        json.loads(l)
        for l in (ROOT / "reports/fd1/local_probes.redacted.jsonl")
        .read_text(encoding="utf8")
        .splitlines()
    ]
    previous = read(ROOT / "protocol/fd1/probe_plan.json")
    entries = []
    constraints = {
        "A": {
            "known": "可见个人资料把候选、专业学位和数项创作署名连在一起。其他返回含院系、师资或其他人。",
            "missing": [
                "亲属和其任职机构之间的直接联系",
                "早期创作经历",
                "给定时期的具体职务",
            ],
            "competing": "其他具名从业者尚未核实。",
        },
        "B": {
            "known": "已有同一职业资料，也有其他带姓名的创作者页面。职业署名不能单独确定亲属或早年经历。",
            "missing": [
                "亲属和其任职机构之间的直接联系",
                "早期创作经历",
                "给定时期的具体职务",
            ],
            "competing": "多名候选各自可能只合部分条件。",
        },
    }
    for s in previous["states"][:2]:
        id = s["id"]
        view = prefix(load_trace(s["run"]), s["after_search"])
        assert sha(canonical(view)) == s["state_sha256"]
        dump(FD / "prefixes" / (id + ".json"), view)
        for arm in previous["arm_order"][id]:
            key = id + "-" + arm
            rec = read(LOCAL / "fd1/probe" / (key + ".receipt.json"))["action"][
                "actions"
            ][0]
            query = json.loads(rec["arguments_raw"])["query"]
            digest = sha(query.encode())
            released = next(p for p in probes if p["call_id"] == key)[
                "ordered_actions"
            ][0]
            assert digest == released["query_sha256"] and rec["name"] == "search"
            dump(FD / "queries" / (key + ".json"), {"query": query})
            entries.append(
                {
                    "id": key,
                    "state": id,
                    "arm": arm,
                    "query_position": 1,
                    "query_sha256": digest,
                    "prefix_hash": s["state_sha256"],
                    "source": "original_FD1_receipt",
                }
            )
    dump(
        PROTO / "local_plan.json",
        {
            "queries": entries,
            "states": constraints,
            "calibration": [
                {"run": "V01-o3", "step": 1},
                {"run": "V01-gpt5", "step": 2},
                {"run": "V01-o3", "step": 1, "repeat": True},
            ],
            "auditing": "Use shuffled return IDs; inspect visible previous windows and new windows without arm labels, then reveal. Compare independent facts and direct task relations separately; reviewer knows FD1.",
        },
    )
    pricing = "https://api-docs.deepseek.com/quick_start/pricing/"
    dest = FD / "system/prices.html"
    if not dest.exists():
        r = requests.get(pricing, timeout=12)
        r.raise_for_status()
        dest.write_bytes(r.content)
    dump(
        PROTO / "price_snapshot.json",
        {
            "url": pricing,
            "html_sha256": sha(dest.read_bytes()),
            "currency": "USD per million tokens",
            "peak": {"hit": 0.006, "miss": 0.30, "out": 1.20},
            "offpeak": {"hit": 0.003, "miss": 0.15, "out": 0.60},
            "peak_utc": "01-04, 06-10 weekdays except Chinese public holidays",
            "deployment": "DeepSeek-V4.1-Flash-1017",
            "reservation": "peak miss input plus maximum output; retain at least $0.04 for final answers and judging",
            "study_date_utc": "2026-12-03",
        },
    )
    info = metadata()
    for f in ("experience/deepseek/finder.md", "README.md"):
        x = next(x for x in locked["finder_artifacts"]["files"] if x["path"] == f)
        assert sha((ART / f).read_bytes()) == x["sha256"]
    assert (
        subprocess.check_output(
            ["git", "-C", str(VENDOR), "rev-parse", "HEAD"], text=True
        ).strip()
        == FINDER_REV
    )
    files = [{k: v for k, v in f.items() if k != "url"} for f in selected()]
    dump(
        PROTO / "sources.lock.json",
        {
            "base_commit": BASE,
            "finder_code": locked["finder_code"],
            "manual_and_release": locked["finder_artifacts"],
            "question_dataset": {
                "repo": "Tevatron/browsecomp-plus",
                "revision": BCP_REV,
                "use": "FD1 cached projections; only three preselected val items",
                "split_hashes": locked["benchmark"]["split_fingerprints"],
            },
            "retrieval_resources": {
                k: {i: v[i] for i in ("repo", "sha", "license")}
                for k, v in info.items()
            },
            "files": files,
            "runtime_wheel": CUDA_WHEEL,
            "tevatron_revision": "67eb67604c0e7d1753fefe3b232ddfb84795f5ea",
            "source_of_tevatron_pin": "fixed FINDER vendored BrowseComp-Plus uv.lock",
            "attribution": "FINDER authors (CC BY 4.0), Tevatron BrowseComp-Plus authors, Qwen Team. Upstream artifacts are obtained at their licensed repositories.",
        },
    )
    dump(
        PROTO / "plan.json",
        {
            "stage": "FD2",
            "preflight_utc": T0,
            "setup_cutoff_utc": "2026-12-03T08:05:02+00:00",
            "hard_cutoff_utc": "2026-12-03T08:50:02+00:00",
            "post_ready_minutes": 45,
            "reserve_close_minutes": 5,
            "paid_attempts": 160,
            "search_attempts": 180,
            "budget_usd": 0.50,
            "final_and_grading_floor_usd": 0.04,
            "model_concurrency": 1,
            "retrieval_concurrency": 1,
            "search_per_arm": 12,
            "decisions_per_arm": 12,
            "final_permission": 1,
            "design_basis": "Before FD2 results: 8 GB GPU, partial host offload and peak token tariffs. Use the same 12/12 limit across all six planned trajectories to prioritize complete pairs.",
            "model": "deepseek-flash",
            "thinking": {"type": "enabled"},
            "reasoning_effort": "low",
            "top_p": 0.95,
            "max_tokens": 8192,
            "judge": "Same model/effort, isolated original BCP grading template; confidence is separate from evidence. Exact casefold/whitespace equality shortcut, no change to names/numbers.",
            "local_extra_queries": 0,
            "cache": "None. Every accepted tool call is executed; no cross-arm histories.",
            "decision_rule": "Execute four real queries first. Freeze exactly one reversible post-tool reminder if a supported anchor and unresolved relation are visible and actual retrieval does not contradict the direction. An absence of local advantage is labeled unsupported. If clearly misleading, original-only diagnosis.",
            "selection": "V01/V04/V03 from independent FD1 val100; no new fourth item, no replacements",
            "next_stage_authorized": False,
        },
    )
    # Retain the original guide byte-for-byte.
    guide = ROOT / "FINDER_FD2_LIVE_INTERVENTION_GUIDE.md"
    published_guide = ROOT / "docs/FINDER_FD2_LIVE_INTERVENTION_GUIDE.md"
    if guide.exists():
        shutil.copyfile(guide, published_guide)
    elif not published_guide.is_file():
        raise FileNotFoundError("FD2 guide absent from workspace and published docs")


if __name__ == "__main__":
    freeze()
