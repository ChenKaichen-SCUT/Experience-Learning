"""Lock official source bytes and HTTP column projections. Large corpus columns are never requested."""

import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor

import requests
from common import (
    ART,
    ART_REV,
    BCP_REV,
    CODE,
    FINDER_REV,
    LOCAL,
    PROTO,
    canonical,
    dump,
    read,
    sha,
)
from fd1_sources import (
    BASE,
    MODELS,
    PLAN,
    PRIVATE,
    RUN_REPO,
    RUN_REV,
    RUNS,
    digest_file,
    verified_splits,
)

WEB = PRIVATE / "web"
SCORE_REV = "11cd1768405cf2d505bb27b9f2a1ad68e797c998"
URLS = {
    "run_card": f"{BASE}/api/datasets/{RUN_REPO}/revision/{RUN_REV}",
    "run_tree": f"{BASE}/api/datasets/{RUN_REPO}/tree/{RUN_REV}/qwen3-embed-8b",
    "official_leaderboard": f"{BASE}/datasets/Tevatron/BrowseComp-Plus-results/resolve/{SCORE_REV}/agent_results.csv",
    "prices": "https://api-docs.deepseek.com/quick_start/pricing/",
    "thinking": "https://api-docs.deepseek.com/guides/thinking_mode/",
}
VENDOR = "third_party/BrowseComp-Plus/"
FILES = [
    "src/search_ttl/agent/prompts.py",
    "src/search_ttl/agent/search_agent.py",
    "src/search_ttl/experience/staged_playbook.py",
    "src/search_ttl/reflector/querychain_staged.py",
    "src/search_ttl/curator/react_staged.py",
    "scripts/data_prep/ttl/build_split.py",
    VENDOR + "scripts_build_index/download_and_decrypt_run.py",
    VENDOR + "scripts_build_index/decrypt_dataset.py",
    VENDOR + "searcher/searchers/base.py",
    VENDOR + "README.md",
    VENDOR + "docs/netmind_mcp.md",
]


def snapshot():
    WEB.mkdir(parents=True, exist_ok=True)

    def take(item):
        key, url = item
        path = WEB / key
        if not path.exists():
            response = requests.get(url, timeout=(7, 20))
            response.raise_for_status()
            path.write_bytes(response.content)
        return key, {
            "url": url,
            "bytes": path.stat().st_size,
            "sha256": digest_file(path),
            "http_status": 200,
        }

    with ThreadPoolExecutor(4) as pool:
        dump(WEB / "receipts.json", dict(pool.map(take, URLS.items())))


def lock():
    prior = read(PROTO / "sources.lock.json")
    official = read(PRIVATE / "run_meta.json")
    splits = verified_splits()
    card = read(WEB / "run_card")
    for m in MODELS:
        path = RUNS / (m + ".jsonl")
        if (
            path.stat().st_size != official[m]["bytes"]
            or digest_file(path) != official[m]["sha256"]
        ):
            raise ValueError("Official file integrity failed")
    head = subprocess.check_output(["git", "-C", str(CODE), "rev-parse", "HEAD"], text=True).strip()
    if head != FINDER_REV:
        raise ValueError("Unexpected FINDER source revision")
    code = []
    for rel in FILES:
        blob = subprocess.check_output(["git", "-C", str(CODE), "show", f"{FINDER_REV}:{rel}"])
        work = (CODE / rel).read_bytes()
        if work.replace(b"\r\n", b"\n") != blob.replace(b"\r\n", b"\n"):
            raise ValueError("Source modified: " + rel)
        code.append(
            {
                "path": rel,
                "git_blob_bytes": len(blob),
                "git_blob_sha256": sha(blob),
                "local_bytes": len(work),
                "local_sha256": sha(work),
            }
        )
    kept = [
        x
        for x in prior["artifacts"]["files"]
        if x["path"] in ("README.md", "experience/deepseek/finder.md")
    ]
    if any(digest_file(ART / x["path"]) != x["sha256"] for x in kept):
        raise ValueError("Manual or data card changed")
    ranges = read(PRIVATE / "projection_receipts.json")
    paper = next(x for x in prior["paper"]["files"] if x["name"] == "paper.html")
    if digest_file(LOCAL / paper["name"]) != paper["sha256"]:
        raise ValueError("Cached paper differs")
    web = read(WEB / "receipts.json")
    for key, v in web.items():
        if digest_file(WEB / key) != v["sha256"]:
            raise ValueError("Web snapshot changed")
    data = {
        "fd0_base": read(PLAN / "plan.json")["fd0_base"],
        "prior_lock": "protocol/fd0/sources.lock.json",
        "research_use": "Local review of public validation material. Only derived, redacted observations and hashes redistributed.",
        "external_runs": {
            "repository": RUN_REPO,
            "url": f"{BASE}/datasets/{RUN_REPO}",
            "revision": RUN_REV,
            "license": (card.get("cardData") or {}).get("license"),
            "access": {"private": card["private"], "gated": card.get("gated", False)},
            "license_note": "No declared license observed in the fixed run dataset metadata. Official benchmark documentation publishes the trajectories for research. The benchmark dataset's MIT declaration is separate.",
            "files": official,
            "status": "downloaded_and_verified_against_HF_LFS",
            "retriever": "qwen3-embed-8b",
            "configuration": "Official benchmark main defaults: top 5, 512 token context limit; selected records return exactly five original snippets. Per-run tokenizer, budgets, system prompt, model snapshot and optional document-tool availability are not recorded. No full-document calls observed.",
        },
        "benchmark": {
            "repository": "Tevatron/browsecomp-plus",
            "revision": BCP_REV,
            "license": prior["question_ids"]["license"],
            "use": "Query ID, question and answer ciphertext, gold/evidence document identifiers only. No gold text, evidence text or corpus.",
            "bytes_projected": sum(r["bytes"] for s in ranges for r in s["ranges"]),
            "shards": [
                dict(
                    **s,
                    file_bytes=next(
                        x["file_bytes"]
                        for x in prior["question_ids"]["shards"]
                        if x["path"] == s["path"]
                    ),
                )
                for s in ranges
            ],
            "col_names": [
                "query_id",
                "query",
                "answer",
                "gold_docs.list.element.docid",
                "evidence_docs.list.element.docid",
            ],
            "split_fingerprints": {
                k: {"n": len(v), "sha256": sha(canonical(sorted(v)))} for k, v in splits.items()
            },
        },
        "finder_artifacts": {
            "repository": "Yinxxx/finder-bcp-artifacts",
            "revision": ART_REV,
            "license": prior["artifacts"]["license"],
            "status": "FD0 cache verified",
            "use": "Published catalog and original DeepSeek playbook: 16 learned entries plus fixed scaffold",
            "files": kept,
        },
        "finder_code": {
            "repository": prior["code"]["upstream"],
            "revision": FINDER_REV,
            "license": prior["code"]["license"],
            "status": "FD0 checkout verified",
            "files": code,
            "use": "Official prompt rendering, tool definition, split and decryption, review of playbook workflow",
        },
        "paper": {
            "url": prior["paper"]["url"],
            "version": prior["paper"]["version"],
            "license": prior["paper"]["license"],
            "file": paper,
            "use": "Protocol and source context, cached HTML verified",
        },
        "leaderboard": {
            "repository": "Tevatron/BrowseComp-Plus-results",
            "revision": SCORE_REV,
            "path": "agent_results.csv",
            "use": "Aggregate metrics only, unsuitable for scoring individual trajectories",
        },
        "small_web_snapshots": web,
        "model_api": {
            "url": "https://api.deepseek.com",
            "models": "official /models availability receipt in private probe directory; no tokens or credentials published",
            "deployment_as_documented": "DeepSeek-V4.1-Flash-1017",
            "pricing_snapshot_applies_to": "2026-12-03 05 UTC; outside peak hours",
            "use": "Only the next decision on selected validation prefixes",
        },
        "original_finder_val": {
            "local_authorized_logs": 0,
            "public_release_contains_full_val_traces": False,
        },
        "live_retrieval": {
            "executed": False,
            "reason": "No verified local matching index. Vendored remote-service instructions require a separate account/token. Historical windows are available.",
        },
    }
    dump(PLAN / "sources.lock.json", data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["snapshot", "lock"])
    cmd = p.parse_args().command
    {"snapshot": snapshot, "lock": lock}[cmd]()
