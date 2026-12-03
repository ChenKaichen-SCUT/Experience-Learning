"""Lock reused assets, current provider tariffs, and a single official model-inventory receipt."""

import hashlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import requests
from common import ART, ROOT, dump, read, sha
from fd4_paths import FD, OLD, P, iso

BASE = "100abda21181d2b0bf63d16f61368309cec31f8a"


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
            "fd3_base": BASE,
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


def prices():
    from html import unescape

    url = "https://api-docs.deepseek.com/quick_start/pricing/"
    r = requests.get(url, timeout=(5, 15))
    r.raise_for_status()
    table = re.search(
        r"<table\b[^>]*>(.*?)</table>", r.text, re.DOTALL | re.IGNORECASE
    ).group(1)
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


def check():
    prices()
    resources()
    old = ROOT / "protocol/fd3"
    for name in ("config.redacted.json", "sources.lock.json", "repair_plan.json"):
        assert read(old / name)
    price = read(P / "price_snapshot.json")
    html = (FD / "system/prices.html").read_text(encoding="utf8")
    assert "384K" in html and "1M" in html and price["deployment"] in html
    data = requests.get(
        "https://api-docs.deepseek.com/api/create-chat-completion/", timeout=(5, 20)
    )
    data.raise_for_status()
    assert all(k in data.text for k in ("max_tokens", "tools", "reasoning_effort"))
    dump(
        P / "api_schema.json",
        {
            "verified_utc": iso(),
            "schema_url": data.url,
            "response_sha256": sha(data.content),
            "maximum_output": 384000,
            "context": 1000000,
            "requested_output": 16384,
            "tariffs": price["html_sha256"],
        },
    )


if __name__ == "__main__":
    check()
