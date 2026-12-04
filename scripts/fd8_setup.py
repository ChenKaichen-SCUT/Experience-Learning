"""Integrity, development-only selection and pre-registration; no generation endpoint is called."""

import re
import subprocess
from difflib import SequenceMatcher

from fd1_data import decrypt
from fd1_sources import PRIVATE, scan_ids, verified_splits
from fd8_common import (
    ARMS,
    BASE,
    FD,
    FILES,
    LOCAL,
    MANUAL,
    ROOT,
    P,
    digest,
    filehash,
    init,
    lock,
    read,
    sha,
    time_lock,
    tool,
)


def integrity():
    from fd4_tools import READ
    from fd6_sandbox import IMAGE, LIMIT
    from fd6_setup import resources

    init()
    assert (
        subprocess.check_output(["git", "rev-parse", BASE], text=True).strip() == BASE
    )
    material = resources()
    assert material == read(ROOT / "protocol/fd6/sources.lock.json")
    assert (
        filehash(MANUAL) == material["manual_sha256"] and MANUAL.stat().st_size == 37951
    )
    lock(
        P / "sources.lock.json",
        {
            **material,
            "base": BASE,
            "experience_revision": "a59109512ba3b4fae8673efed9dd8159c4c1ee77",
            "dataset_revision": "144cff8e35b5eaef7e526346aa60774a9deb941f",
            "index_shape": [100195, 4096],
            "image": IMAGE,
            "worker_bytes": LIMIT,
            "workspace": ".local/parallel_runs/fd8",
            "second_ledger": False,
        },
    )
    assets = {a: {"name": tool(a)[1]["name"], "files": tool(a)[2]} for a in FILES}
    assets["H"] = {
        "source": {
            f: filehash(ROOT / f)
            for f in ("scripts/fd4_tools.py", "scripts/fd7_runner.py")
        },
        "schema_sha256": digest(READ),
        "call": "fd4_tools.page_of; fd7_runner.Run.operate reference branch",
    }
    assets["common"] = {
        "manual": filehash(MANUAL),
        "dispatch": filehash(ROOT / "scripts/experiment_runtime/dispatch.py"),
        "extra_experience": False,
    }
    lock(P / "assets.lock.json", assets)
    # Original documentation fetcher includes an FD7-specific estimate. Keep only provider information.
    if not (P / "price_snapshot.json").exists():
        from html import unescape

        import requests
        from fd7_control import MAX_OUTPUT, TARIFF

        receipts = {}
        for key, url in {
            "usd": "https://api-docs.deepseek.com/quick_start/pricing/",
            "cny": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
            "api": "https://api-docs.deepseek.com/api/create-chat-completion/",
        }.items():
            rsp = requests.get(url, timeout=(12, 45))
            rsp.raise_for_status()
            text = unescape(re.sub("<[^>]+>", " ", rsp.content.decode("utf8")))
            if key == "api":
                assert str(MAX_OUTPUT) in text and "reasoning_effort" in text
            else:
                assert "384K" in text and "DeepSeek-V4.1-Flash-1017" in text
                for n in (
                    ["0.003", "0.15", "0.6"] if key == "usd" else ["0.02", "1", "4"]
                ):
                    assert n in text
            receipts[key] = {"url": url, "sha256": sha(rsp.content)}
            (FD / "system" / (key + ".html")).write_bytes(rsp.content)
        time_lock(
            P / "price_snapshot.json",
            {
                "docs": receipts,
                "offpeak_per_million": TARIFF,
                "peak_multiplier": 2,
                "peak_UTC": "weekday 01-04 or 06-10 excluding PRC holidays",
                "context": 1048576,
                "maximum_output": MAX_OUTPUT,
                "model": "deepseek-flash",
            },
        )
    print(
        "Verified resources",
        len(material["resources"]),
        "assets",
        len(FILES),
        flush=True,
    )


def selection():
    init()
    if (P / "new_queue.json").exists():
        return read(P / "new_queue.json")
    val = set(verified_splits()["validation"])
    excluded = {}

    def mark(q, reason):
        if q in val:
            excluded.setdefault(q, set()).add(reason)

    prior_text = []
    for stage in ("fd2", "fd3", "fd4", "fd5", "fd6", "fd7"):
        for f in (LOCAL / stage / "scoring").glob("*.gold.json"):
            mark(str(read(f).get("qid")), "previous_question")
        for folder in ("runs", "cases"):
            for f in (LOCAL / stage / folder).glob("*.input.json"):
                prior_text.append(read(f)["question"])
    for f in (
        PRIVATE / "chosen.json",
        LOCAL / "fd3/sample_private.json",
        LOCAL / "fd5/sample_private.json",
        LOCAL / "fd6/cases/selection.json",
        LOCAL / "fd7/cases/selection.json",
    ):
        for row in read(f):
            mark(str(row["qid"]), "reserved_or_previously_selected")
    for q in scan_ids():
        mark(q, "external_screen")
    for q in read(LOCAL / "fd3/screen.json"):
        mark(q, "external_screen")
    cache = {}
    for f in (
        PRIVATE / "projected_encrypted.json",
        LOCAL / "fd3/new_validation_encrypted.json",
        LOCAL / "fd3/fallback_encrypted.json",
        LOCAL / "fd7/reviewer/val_projection.json",
    ):
        if f.exists():
            cache.update(read(f))
    for q in list(cache):
        if q in val and q in excluded:
            prior_text.append(decrypt(cache[q]["query"]))
    queue = sorted(val - set(excluded), key=lambda q: sha(("FD8-v1|val|" + q).encode()))

    def norm(s):
        return " ".join(re.findall(r"\w+", s.casefold()))

    old = list({norm(s) for s in prior_text})
    picked = []
    rows = []
    from fd5_sample import projected

    while len(picked) < 12 and queue:
        take = queue[: 12 - len(picked)]
        del queue[: len(take)]
        wanted = set(take) - set(cache)
        if wanted:
            stash = (
                FD
                / "reviewer"
                / ("projection-" + digest(sorted(wanted))[:16] + ".json")
            )
            if not stash.exists():
                v, _ = projected(wanted)
                lock(stash, v)
            cache.update(read(stash))
        for q in take:
            question = decrypt(cache[q]["query"])
            t = norm(question)
            sim = max(SequenceMatcher(None, x, t, autojunk=False).ratio() for x in old)
            if sim >= 0.85:
                mark(q, "near_duplicate")
                continue
            i = len(picked)
            cid = f"U{i + 1:02d}"
            arm_order = list(ARMS[i % 5 :] + ARMS[: i % 5])
            picked.append(q)
            old.append(t)
            lock(FD / "cases" / (cid + ".input.json"), {"question": question})
            lock(
                FD / "scoring" / (cid + ".gold.json"),
                {"target": decrypt(cache[q]["answer"])},
            )
            rows.append(
                {
                    "case": cid,
                    "cohort": "core" if i < 8 else "reserve",
                    "qid_sha256": sha(q.encode()),
                    "question_sha256": sha(question.encode()),
                    "order": arm_order,
                    "max_similarity": round(sim, 6),
                    "prior_known_exposure": "none_in_logged_studies",
                }
            )
    if len(picked) != 12:
        raise ValueError("Insufficient independent validation items")
    lock(FD / "reviewer/selection.json", dict(zip((r["case"] for r in rows), picked)))
    return time_lock(
        P / "new_queue.json",
        {
            "validation": len(val),
            "selection": "ascending SHA256(FD8-v1|val|+qid); previous selection/reservation and screened external finals excluded; normalized SequenceMatcher >=0.85 excluded",
            "cases": rows,
            "exclusions": {
                sha(q.encode()): sorted(z) for q, z in sorted(excluded.items())
            },
            "reserve_trigger": "all four if eight core O scores have <=1 known failures OR <2 independently confirmed O hidden-field opportunities; unknown separately",
            "order_rule": "balanced cyclic rotation in hashed question order",
            "strict_new": True,
        },
    )
