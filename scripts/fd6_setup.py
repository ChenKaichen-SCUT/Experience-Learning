"""Pin local resources, documentation, source boundaries, and independent queues before generation."""

import hashlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from html import unescape

import requests
from common import LOCAL, ROOT, read, sha
from fd6_control import MAX_OUTPUT, TARIFF
from fd6_paths import (
    BASE,
    FD,
    LEARN,
    MANUAL,
    OLD,
    REPLAY,
    SOURCE,
    TRANSFER,
    VENDOR,
    P,
    immutable,
    initialize,
    utc,
)
from fd6_sample import freeze


def resources():
    old = read(ROOT / "protocol/fd5/sources.lock.json")

    def verify(x):
        cand = list(
            (OLD / "data" / x["resource"].split("/")[0]).rglob(
                x["resource"].split("/")[-1]
            )
        )
        hits = [p for p in cand if p.is_file() and p.stat().st_size == x["bytes"]]
        if len(hits) != 1:
            raise ValueError(x["resource"])
        with hits[0].open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == x["sha256"]
        return x

    with ThreadPoolExecutor(3) as ex:
        items = list(ex.map(verify, old["revalidated_files"]))
    assert sha(MANUAL.read_bytes()) == old["manual"]["sha256"]
    assert (
        subprocess.check_output(
            ["git", "-C", str(VENDOR), "rev-parse", "HEAD"], text=True
        ).strip()
        == old["finder_revision"]
    )
    return {
        "resources": items,
        "total_bytes": sum(x["bytes"] for x in items),
        "manual_sha256": old["manual"]["sha256"],
        "finder": old["finder_revision"],
        "deployed_search_agent_sha256": sha(SOURCE.read_bytes()),
        "large_files_downloaded": 0,
    }


def setup():
    initialize()
    if (P / "plan.json").exists():
        return
    freeze()
    plan = {
        "base": BASE,
        "learning_order": LEARN,
        "held_history": TRANSFER,
        "fixed_responses": sorted(REPLAY),
        "new_core": 4,
        "reserve": 2,
        "open_reserves": "All comparable groups on both if zero scorable O failures on the four core questions.",
        "max_operations": 50,
        "max_regular_decisions": 50,
        "terminal": "one no-tool budget final",
        "candidate_rounds_per_arm_per_source": 2,
        "model": "deepseek-flash",
        "expected_fingerprint": read(LOCAL / "fd5/system/provider.json")["fingerprint"],
        "thinking": "enabled",
        "reasoning_effort": "low",
        "top_p": 0.95,
        "max_output": MAX_OUTPUT,
        "context_advertised": "1M",
        "cost_authorization": "User requests real paid FD6 using the existing DeepSeek account for the fixed study. Check available provider funds and reserve each request. No top-up or expansion.",
        "safety": "Docker Python image pinned by digest, no network or host mounts, non-root, read-only root and bounded memory/CPU/process/output. Generated workflow uses a pure routing interface.",
        "primary": "Current ordinary visible final from provider only; unresolved stop or technical failure unknown. Official compatibility score separately. Independent blind functional support checked by verbatim witness.",
        "acceptance": "Source measured benefit over O (supported rescue, better validated support, or fewer operations at equal supported correctness), or exact recorded contract fixed. Success protection required. Distinguish combined changes.",
        "attempts": "First valid completion per logical opportunity. At most one predefined technical recovery for known unusable responses, never reissue ambiguous paid requests.",
        "diagnostic_material": "Complete authentic visible source trace, original harness source, source manual/schema, actual runtime metadata and only own prior assets and source feedback. No hidden fields, later study reports, other arms or held cases.",
        "sealed_utc": utc(),
    }
    immutable(P / "sources.lock.json", resources())
    docs = {}
    for name, url in {
        "usd": "https://api-docs.deepseek.com/quick_start/pricing/",
        "cny": "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/",
        "api": "https://api-docs.deepseek.com/api/create-chat-completion/",
    }.items():
        r = requests.get(url, timeout=(10, 45))
        r.raise_for_status()
        (FD / "system" / (name + ".html")).write_bytes(r.content)
        s = unescape(re.sub("<[^>]+>", " ", r.content.decode("utf8")))
        if name == "api":
            assert "393216" in s and "reasoning_effort" in s
        else:
            assert "1M" in s and "384K" in s and "DeepSeek-V4.1-Flash-1017" in s
        docs[name] = {"url": url, "sha256": sha(r.content)}
    immutable(
        P / "price_snapshot.json",
        {
            "sources": docs,
            "offpeak_per_million": TARIFF,
            "peak_multiplier": 2,
            "peak_hours_utc": "01–04 and 06–10 UTC, weekdays except Chinese holidays",
            "unit_order": ["hit", "miss", "output"],
        },
    )
    from fd6_cases import setup as cases

    cases()
    immutable(P / "plan.json", plan)


if __name__ == "__main__":
    setup()
