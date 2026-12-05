"""Verify pinned inputs and freeze the collection, learning and validation rules before payment."""

import re
import subprocess
import sys
from html import unescape

import requests
import yaml
from common import ART_REV, BCP_REV, CODE, FINDER_REV
from fd9_common import (
    BASE,
    FD,
    MANUAL,
    ROOT,
    VENDOR,
    A,
    P,
    digest,
    filehash,
    lock,
    manifest,
    publish_bytes,
    read,
    setup,
    sha,
    time_lock,
    upstream,
)

GUIDE = ROOT / "docs/FINDER_FD9_EXPERIENCE_LEARNABILITY_GUIDE.md"
COMPONENTS = [
    "src/search_ttl/reflector/querychain_staged.py",
    "src/search_ttl/curator/react_staged.py",
    "src/search_ttl/experience/staged_playbook.py",
    "src/search_ttl/trainer/ttl_trainer.py",
    "config/ttl/curator/react_staged.yaml",
    "config/ttl/reflector/querychain_staged.yaml",
    "config/ttl/experience/staged_playbook.yaml",
]


def resources():
    from fd6_setup import resources as check

    setup()
    x = check()
    old = read(ROOT / "protocol/fd8/sources.lock.json")
    assert all(v == old[k] for k, v in x.items())
    for repo in (VENDOR, CODE):
        assert (
            subprocess.check_output(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
            ).strip()
            == FINDER_REV
        )
    for n in COMPONENTS:
        body = subprocess.check_output(
            ["git", "-C", str(VENDOR), "cat-file", "blob", FINDER_REV + ":" + n]
        )
        assert (
            (VENDOR / n).read_bytes().replace(b"\r\n", b"\n")
            == body.replace(b"\r\n", b"\n")
            == (CODE / n).read_bytes().replace(b"\r\n", b"\n")
        )
    return lock(
        P / "sources.lock.json",
        {
            **x,
            "fd8_base": BASE,
            "asset_revision": ART_REV,
            "dataset_revision": BCP_REV,
            "upstream_components": {n: filehash(VENDOR / n) for n in COMPONENTS},
            "router": filehash(ROOT / "patches/runtime/parallel-host.patch"),
            "reader": filehash(ROOT / "scripts/fd4_tools.py"),
        },
    )


def old_checks():
    setup()
    for args in [
        ["scripts/fd8_release.py", "verify"],
        ["scripts/verify_parallel_release.py"],
        [
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_parallel_runtime.py",
            "-v",
        ],
    ]:
        subprocess.run(
            [sys.executable, *args], cwd=ROOT, check=True, capture_output=True
        )
    dest = FD / "system/router-guards.json"
    if not dest.exists():
        subprocess.run(
            [
                sys.executable,
                "scripts/verify_parallel_runtime.py",
                "guards",
                "--output",
                str(dest),
            ],
            cwd=ROOT,
            check=True,
        )
    g = read(dest)["guards"]
    assert len(g) == 24 and all(r["same_as_reference"] for r in g)
    return lock(
        FD / "system/old-verifications.json",
        {
            "fd8_release_verified": True,
            "parallel_release_verified": True,
            "parallel_unit_tests": 12,
            "router_protections": len(g),
            "router_sha256": digest(g),
        },
    )


def prices():
    if (P / "prices.json").exists():
        return
    checks = {}
    for name, url in {
        "usd": "https://api-docs.deepseek.com/quick_start/pricing/",
        "cny": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
        "api": "https://api-docs.deepseek.com/api/create-chat-completion/",
    }.items():
        res = requests.get(url, timeout=(15, 45))
        res.raise_for_status()
        data = res.content
        text = unescape(re.sub("<[^>]+>", " ", data.decode()))
        if name == "api":
            assert "393216" in text and "reasoning_effort" in text
        else:
            assert "DeepSeek-V4.1-Flash-1017" in text and "384K" in text
            assert all(
                n in text
                for n in (
                    ["0.003", "0.15", "0.6"] if name == "usd" else ["0.02", "1", "4"]
                )
            )
        publish_bytes(FD / "system" / (name + ".html"), data)
        checks[name] = {"url": url, "sha256": sha(data)}
    time_lock(
        P / "prices.json",
        {
            "model": "deepseek-flash",
            "version": "DeepSeek-V4.1-Flash-1017",
            "context": 1048576,
            "max_output": 393216,
            "USD_per_million": [0.003, 0.15, 0.6],
            "CNY_per_million": [0.02, 1, 4],
            "peak_multiplier": 2,
            "peak_UTC": "weekdays 01-04 or 06-10 excluding Chinese public holidays",
            "seed": "no request seed in published chat-completion interface",
            "receipts": checks,
        },
    )


def configuration():
    upstream()
    from fd4_tools import READ
    from fd5_http import search_schema
    from search_ttl.agent.prompts import render_system_prompt
    from search_ttl.experience.staged_playbook import STAGES, StagedPlaybook

    empty = StagedPlaybook.from_omegaconf(None).render()
    publish_bytes(A / "K.md", empty.encode())
    fixed = [
        line
        for stage in STAGES.values()
        for line in ["## " + stage["title"], *stage["desc"]]
    ]
    full = MANUAL.read_text(encoding="utf8")
    assert all(
        line in v
        for line in fixed
        for v in [
            full,
            empty,
            (ROOT / "protocol/fd5/diagnostic_skeleton.md").read_text(encoding="utf8"),
        ]
    )
    assert (
        render_system_prompt(None) == render_system_prompt("")
        and filehash(MANUAL)
        == "9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5"
    )
    counts = {
        s.name: s.bullet_count for s in StagedPlaybook.from_text(full).list_sections()
    }
    assert sum(counts.values()) == 16
    pin = yaml.safe_load((VENDOR / COMPONENTS[4]).read_text(encoding="utf8"))["curator"]
    return lock(
        P / "config.redacted.json",
        {
            "K_sha256": filehash(A / "K.md"),
            "F_sha256": filehash(MANUAL),
            "F_bytes": len(MANUAL.read_bytes()),
            "F_stage_counts": counts,
            "stage_preambles_sha256": digest(fixed),
            "original_empty_markers": True,
            "system_sha256": {
                a: sha(render_system_prompt(v).encode())
                for a, v in [("N", None), ("K", empty), ("F", full)]
            },
            "schema_sha256": digest([search_schema(), READ]),
            "curator_yaml": {
                k: pin[k]
                for k in (
                    "conservativeness",
                    "char_budget",
                    "reject_if_over_budget_ratio",
                    "max_bullets_per_section",
                )
            },
            "actor": {
                "model": "deepseek-flash",
                "top_p": 0.95,
                "reasoning_effort": "low",
                "thinking": "enabled",
                "max_tokens": 393216,
            },
            "manual_allocation": "K on source; N/K/F/L on validation",
            "learning_model": "same frozen paid deployment via shared ledger",
        },
    )


def freeze():
    setup()
    from fd9_sample import select

    select()
    if not (P / "sources.lock.json").exists():
        resources()
    if not (FD / "system/old-verifications.json").exists():
        old_checks()
    configuration()
    prices()
    required = [
        "sample_manifest.redacted.json",
        "exposure_audit.json",
        "sources.lock.json",
        "prices.json",
        "config.redacted.json",
        "learning_rules.md",
        "score_rules.md",
        "prompts/compare.txt",
        "prompts/reflect.txt",
        "prompts/curate.txt",
        "prompts/support.txt",
    ]
    plan = time_lock(
        P / "plan.json",
        {
            "base": BASE,
            "inputs": {n: filehash(P / n) for n in required},
            "code": {
                n: filehash(ROOT / "scripts" / n)
                for n in (
                    "fd9_protocol.py",
                    "fd9_sample.py",
                    "fd9_common.py",
                    "fd9_actor.py",
                    "fd9_score.py",
                    "fd9_learn.py",
                    "fd9.py",
                )
            },
            "source_core": 24,
            "rollouts": 3,
            "source_reserve": 6,
            "trigger": "distinct scorable failed problems < 8 OR independently field-supported mixed problems < 6",
            "validation": manifest()["validation_planned"],
            "arms": ["N", "K", "F", "L"],
            "operations": 50,
            "decisions": 50,
            "terminal": 1,
            "shared_api": 4,
            "branches": 4,
            "independent_learning_sessions": 2,
            "graders": 2,
            "retrievers": 1,
            "batch": 1,
            "primary": "L-K",
            "strong_baseline": "L-F",
            "other_pairs": ["F-K", "K-N", "L-N"],
            "bootstrap_seed": 906,
            "bootstrap_draws": 10000,
            "reflector": "one independent grounded proposal per eligible failed rollout; a separate open contrast review precedes all reflections",
            "curator_batch": 5,
            "collection_retry": "no answer-dependent retry. On ambiguous send keep reservation and stop. Confirmed physical failure is unknown.",
            "close_after": "FD9",
        },
    )
    for n in ["plan.json", "sample_manifest.redacted.json"]:
        publish_bytes(FD / "protocol" / n, (P / n).read_bytes())
    return plan


def check():
    plan = read(P / "plan.json")
    assert filehash(P / "plan.json") == filehash(FD / "protocol/plan.json")
    assert all(filehash(P / n) == v for n, v in plan["inputs"].items())
    assert all(filehash(ROOT / "scripts" / n) == v for n, v in plan["code"].items())
    assert not (FD / "system/closed.json").exists()
