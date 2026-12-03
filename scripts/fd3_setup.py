"""Lock reused assets, current provider tariffs, and a single official model-inventory receipt."""

import hashlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import requests
from common import ART, ROOT, dump, read, sha
from fd3_paths import BASE, FD, OLD, P, iso


def resources():
    inventory = read(ROOT / "reports/fd2/download_inventory.json")

    def checked(f):
        path = OLD / "data" / f["resource"]
        # See the original FD2 resolved path for the wheel and flat model shards.
        if not path.is_file():
            candidates = list(
                (OLD / "data" / f["resource"].split("/")[0]).rglob(path.name)
            )
            if len(candidates) != 1:
                raise RuntimeError("Unresolved cached resource " + f["resource"])
            path = candidates[0]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if path.stat().st_size != f["expected_bytes"] or digest != f["verified_sha256"]:
            raise ValueError("Cached resource changed " + f["resource"])
        return {
            "resource": f["resource"],
            "sha256": digest,
            "bytes": path.stat().st_size,
        }

    with ThreadPoolExecutor(3) as pool:
        verified = list(pool.map(checked, inventory["files"]))
    old = read(ROOT / "protocol/fd2/config.redacted.json")
    manual = ART / "experience/deepseek/finder.md"
    if sha(manual.read_bytes()) != old["manual"]["sha256"]:
        raise ValueError("Manual changed")
    vend = subprocess.check_output(
        ["git", "-C", str(ROOT / "vendor/finder"), "rev-parse", "HEAD"], text=True
    ).strip()
    if vend != old["finder_revision"]:
        raise ValueError("Upstream revision changed")
    dump(
        P / "sources.lock.json",
        {
            "fd2_base": BASE,
            "finder_revision": vend,
            "tevatron_revision": old["tevatron_revision"],
            "manual": old["manual"],
            "public_source_lock": "protocol/fd2/sources.lock.json",
            "old_lock_sha256": sha(
                (ROOT / "protocol/fd2/sources.lock.json").read_bytes()
            ),
            "revalidated_files": verified,
            "total_bytes": sum(x["bytes"] for x in verified),
            "verified_utc": iso(),
        },
    )
    dump(
        P / "config.redacted.json",
        {
            "fd2_base": BASE,
            "manual": old["manual"],
            "actual_retrieval": old["actual_retrieval"],
            "upstream": "SearchAgent.arun",
            "fd2_checkpoint": "",
            "reasoning_aware_retrieval": False,
            "target": "",
            "actor_model": "deepseek-flash",
            "thinking": "enabled",
            "reasoning_effort": "low",
            "top_p": 0.95,
            "max_tokens": 8192,
            "first_run_limits": [50, 50],
            "budget_final": "one uniform no-tool close only after local caps",
            "actor_input": "Official system, original question, own generated messages and real search windows only",
            "scoring": "Original BCP parser, exact whitespace/case or isolated same-model official grader",
            "wire": "FD2 adapter with FD3 accounting and stage clock",
        },
    )


def prices():
    from html import unescape

    url = "https://api-docs.deepseek.com/quick_start/pricing/"
    r = requests.get(url, timeout=(5, 15))
    r.raise_for_status()
    table = re.search(r"<table\b[^>]*>(.*?)</table>", r.text, re.S | re.I).group(1)
    numeric = re.findall(r"\$\s*([0-9.]+)", unescape(re.sub(r"<[^>]+>", " ", table)))
    if numeric[:12] != [
        "0.003",
        "0.022",
        "0.006",
        "0.044",
        "0.15",
        "0.66",
        "0.3",
        "1.32",
        "0.6",
        "1.98",
        "1.2",
        "3.96",
    ]:
        raise ValueError("Tariffs changed; review published table")
    (FD / "system/prices.html").write_bytes(r.content)
    dump(
        P / "price_snapshot.json",
        {
            "url": url,
            "retrieved_utc": iso(),
            "html_sha256": sha(r.content),
            "unit": "USD per million tokens",
            "deployment": "DeepSeek-V4.1-Flash-1017",
            "peak": {
                "hit": float(numeric[2]),
                "miss": float(numeric[6]),
                "out": float(numeric[10]),
            },
            "offpeak": {
                "hit": float(numeric[0]),
                "miss": float(numeric[4]),
                "out": float(numeric[8]),
            },
            "peak_utc": "01-04 and 06-10 UTC weekdays except holidays in China",
            "boundary": "If a request spans a tariff band, retain its full reservation unless its exact cost is known.",
        },
    )


def models():
    from fd3_control import reserve, settle
    from fd3_paths import left

    if (FD / "system/model_list.json").is_file():
        return
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
    reserve(
        "models",
        "http",
        {
            "purpose": "model_inventory",
            "method": "GET",
            "host": "api.deepseek.com",
            "path": "/models",
        },
        setup=True,
    )
    try:
        r = requests.get(
            "https://api.deepseek.com/models",
            headers={"Authorization": "Bearer " + key},
            timeout=(5, min(12, max(1, left()))),
            allow_redirects=False,
        )
        r.raise_for_status()
        actual = [m["id"] for m in r.json()["data"]]
        if "deepseek-flash" not in actual:
            raise RuntimeError("Requested model unavailable")
        dump(
            FD / "system/model_list.json",
            {"utc": iso(), "model_present": True, "sha256": sha(r.content)},
        )
        settle("models", status="ok", known_cost_usd=0, http_status=r.status_code)
    except BaseException as err:
        settle(
            "models", status="error", known_cost_usd=0, error_type=type(err).__name__
        )
        raise


if __name__ == "__main__":
    import sys

    {"resources": resources, "prices": prices, "models": models}[sys.argv[1]]()
