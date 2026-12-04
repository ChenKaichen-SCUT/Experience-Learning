"""Preregister eligibility, arm order, payload ceilings, source branches and read-only historical hashes."""

import hashlib
import re
import subprocess
from html import unescape
import requests
from common import LOCAL, ROOT, read, sha
from fd1_sources import PRIVATE, verified_splits
from fd1_data import decrypt
from fd5_sample import projected
from fd6_setup import resources
from fd6_verify import previous
from fd7_cases import sources
from fd7_guards import choose
from fd7_paths import (
    BASE,
    FD,
    PRIOR,
    P,
    VENDOR,
    digest,
    immutable,
    initialize,
    utc,
)


def prior_hashes():
    old = previous()
    assert old == read(ROOT / "protocol/fd6/prior_files.lock.json")
    keys = {}
    for directory in (
        "cases",
        "http",
        "runs",
        "ops",
        "receipts",
        "scoring",
        "final_assets",
        "resolved",
        "diagnostics",
        "system",
    ):
        for f in sorted((PRIOR / directory).glob("*")):
            if f.is_file() and (f.suffix in (".json", ".sqlite") or f.name == "stop"):
                with f.open("rb") as stream:
                    keys[f.relative_to(PRIOR).as_posix()] = hashlib.file_digest(
                        stream, "sha256"
                    ).hexdigest()
    return {**old, "fd6": {"count": len(keys), "sha256": digest(keys)}}


def selection():
    val = set(verified_splits()["validation"])
    used = {
        str(r["qid"])
        for p in (
            PRIVATE / "chosen.json",
            LOCAL / "fd3/sample_private.json",
            LOCAL / "fd5/sample_private.json",
            PRIOR / "cases/selection.json",
        )
        for r in read(p)
    }
    for st in ("fd2", "fd3", "fd4", "fd5"):
        used.update(
            str(read(p)["qid"]) for p in (LOCAL / st / "scoring").glob("*.gold.json")
        )
    pool = val - used
    items = [
        {
            "case": f"V{i:02d}",
            "qid": q,
            "order": sorted(
                "OBDR", key=lambda a: sha(("FD7-v1|arm|" + q + "|" + a).encode())
            ),
        }
        for i, q in enumerate(
            sorted(pool, key=lambda q: sha(("FD7-v1|val|" + q).encode()))[:6], 1
        )
    ]
    immutable(FD / "cases/selection.json", items)
    return {
        "rule": "SHA256(FD7-v1|val| + query_id)",
        "eligible": len(pool),
        "excluded": len(val & used),
        "excluded_sha256": digest(sorted(val & used)),
        "validation_size": len(val),
        "cases": [
            {
                "case": i["case"],
                "qid_sha256": sha(i["qid"].encode()),
                "order": i["order"],
            }
            for i in items
        ],
    }


def materialize():
    sel = read(FD / "cases/selection.json")
    cache = {}
    for p in (
        PRIVATE / "projected_encrypted.json",
        LOCAL / "fd3/new_validation_encrypted.json",
        LOCAL / "fd3/fallback_encrypted.json",
        FD / "reviewer/val_projection.json",
    ):
        if p.exists():
            cache.update(read(p))
    needed = {i["qid"] for i in sel} - set(cache)
    n = 0
    if needed:
        more, n = projected(needed)
        immutable(FD / "reviewer/val_projection.json", more)
        cache.update(more)
    for i in sel:
        z = cache[i["qid"]]
        c = i["case"]
        immutable(FD / "cases" / (c + ".input.json"), {"question": decrypt(z["query"])})
        immutable(FD / "scoring" / (c + ".gold.json"), {"target": decrypt(z["answer"])})
    if not (FD / "system/val_loaded.json").exists():
        immutable(
            FD / "system/val_loaded.json",
            {"received_projection_bytes": n, "cases": len(sel)},
        )


def prices():
    from fd7_control import MAX_OUTPUT, TARIFF

    docs = {}
    for k, url in {
        "usd": "https://api-docs.deepseek.com/quick_start/pricing/",
        "cny": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
        "api": "https://api-docs.deepseek.com/api/create-chat-completion/",
    }.items():
        rsp = requests.get(url, timeout=(15, 60))
        rsp.raise_for_status()
        (FD / "system" / (k + ".html")).write_bytes(rsp.content)
        s = unescape(re.sub("<[^>]+>", " ", rsp.content.decode("utf8")))
        if k == "api":
            assert str(MAX_OUTPUT) in s and "reasoning_effort" in s
        else:
            assert "384K" in s and "DeepSeek-V4.1-Flash-1017" in s
        docs[k] = {"url": url, "sha256": sha(rsp.content)}
    return {
        "captured_utc": utc(),
        "official": docs,
        "offpeak_per_million": TARIFF,
        "unit_order": ["cache_hit", "cache_miss", "output"],
        "peak_multiplier": 2,
        "utc_weekday_peak": "01–04, 06–10 excluding official PRC holidays",
        "model": "DeepSeek-V4.1-Flash-1017",
        "context": 1048576,
        "provider_max_output": MAX_OUTPUT,
        "estimated_study_usd": [1, 6],
        "estimate_basis": "Previous FD6 used $1.65 for 805 requests; actual candidate lengths, live continuations and the new-task gate vary. This estimate is not an admission cutoff.",
    }


def freeze():
    initialize()
    if (P / "plan.json").is_file():
        return
    assert (
        subprocess.check_output(["git", "rev-parse", BASE], text=True).strip() == BASE
    )
    res = resources()
    assert res == read(ROOT / "protocol/fd6/sources.lock.json")
    res["upstream_agent_sha256"] = sha(
        subprocess.check_output(
            [
                "git",
                "-C",
                str(VENDOR),
                "show",
                "HEAD:src/search_ttl/agent/search_agent.py",
            ]
        )
    )
    res["fd6_packet_source_sha256"] = sha(
        read(PRIOR / "cases/F04.packet.json")["harness_sources"][
            "search_agent.py"
        ].encode()
    )
    res["deployed_diff_sha256"] = sha(
        subprocess.check_output(
            [
                "git",
                "-C",
                str(VENDOR),
                "diff",
                "HEAD",
                "--",
                "src/search_ttl/agent/search_agent.py",
            ]
        )
    )
    assert res["upstream_agent_sha256"] == res["fd6_packet_source_sha256"]
    immutable(P / "sources.lock.json", res)
    immutable(P / "prior.lock.json", prior_hashes())
    sample = selection()
    immutable(P / "sample_manifest.redacted.json", sample)
    c = sources()
    guards, missing = choose()
    immutable(
        P / "cases.lock.json",
        {"cases": c, "guards": guards, "unavailable_real_guard_categories": missing},
    )
    if not (P / "price_snapshot.json").is_file():
        immutable(P / "price_snapshot.json", prices())
    immutable(
        P / "plan.json",
        {
            "base": BASE,
            "frozen_utc": utc(),
            "sources": ["F04", "T07"],
            "repeats": {"F04": 3, "T07": 1},
            "orders": {"F04": ["BDR", "DRB", "RBD"], "T07": ["DBR"]},
            "slots": 3,
            "max_tools": 50,
            "max_decisions": 50,
            "spent_authorization": "Existing paid account, fixed FD7 tasks, check actual funds and reserve each request, no top-up.",
            "primary": "R over D, then R over B: first and final independently proposed, tested contract changes with normal guards. Three repeats on ONE source.",
            "deployment": "First source-admissible model-retained bundle in repeat 1, independently for each source; otherwise no change.",
            "fresh_gate": "One model-authored repeat-1 workflow passes E1, at least one held true response, restores ordinary visible completion on a held live continuation and retains normal guards.",
            "new_conditions": "Complete manual and fixed reader in all OB D R arms. Only E1 deployment assets. All six conditional questions, first valid sample, randomized frozen arm order.",
            "scheduled_parallelism": "Learning sessions enter in frozen order. Independent held cases or fresh questions may run up to four concurrently. Same transport and task budgets.",
            "expected_fd6_fingerprint": read(PRIOR / "system/format.json")[
                "fingerprint"
            ],
            "prompts": {
                f.name: sha(f.read_bytes()) for f in (P / "prompts").glob("*.txt")
            },
            "max_output": 393216,
            "temperature": "provider default",
            "top_p": 0.95,
            "thinking": "enabled/low",
            "prior_visibility": "Reviewer previously saw FD6 analyses; models obtain only current authentic source and own receipts. Human reference excluded from model payloads.",
        },
    )


if __name__ == "__main__":
    freeze()
