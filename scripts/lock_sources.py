"""Record provenance for a new audit; regular reproductions use the committed lock."""

import importlib.metadata
import platform
import subprocess

import requests
from common import (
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
from download_public import ART_REPO, BCP_REPO, PAPER, UPSTREAM

SOURCE_PATHS = [
    "README.md",
    "LICENSE",
    "scripts/data_prep/ttl/build_split.py",
    "src/search_ttl/agent/prompts.py",
    "src/search_ttl/agent/search_agent.py",
    "src/search_ttl/experience/staged_playbook.py",
    "src/search_ttl/reflector/querychain_staged.py",
    "src/search_ttl/curator/react_staged.py",
    "config/ttl/base.yaml",
    "config/ttl/tools/qwen3-8b.yaml",
    "scripts/experiments/ttl/run_bcp.sh",
    "scripts/ttl/eval_experience.py",
    "third_party/BrowseComp-Plus/searcher/mcp_server.py",
    "scripts/data_prep/third_party/browsecomp-plus.sh",
    "third_party/BrowseComp-Plus/README.md",
    "third_party/BrowseComp-Plus/searcher/tools.py",
    "third_party/BrowseComp-Plus/scripts_build_index/download_indexes.sh",
]


def main():
    files = read(LOCAL / "artifact_files.json")
    official_url = f"https://huggingface.co/api/datasets/{ART_REPO}/tree/{ART_REV}"
    response = requests.get(official_url, params={"recursive": "true"}, timeout=15)
    response.raise_for_status()
    tree = {f["path"]: f for f in response.json()}
    if not all(
        tree[f["path"]]["oid"] == f["git_blob"]
        and tree[f["path"]]["size"] == f["bytes"]
        for f in files
    ):
        raise ValueError("Payload metadata differs from the official Hugging Face tree")
    receipts = read(LOCAL / "id_receipts.json")
    part = (
        read(LOCAL / "download_artifacts.json")
        if (LOCAL / "download_artifacts.json").exists()
        else read(LOCAL / "download_all.json")
    )
    id_part = (
        read(LOCAL / "download_ids.json")
        if (LOCAL / "download_ids.json").exists()
        else part
    )
    code_part = (
        read(LOCAL / "download_code.json")
        if (LOCAL / "download_code.json").exists()
        else part
    )
    upstream = []
    for path in SOURCE_PATHS:
        raw = subprocess.check_output(
            ["git", "-C", str(CODE), "show", f"{FINDER_REV}:{path}"]
        )
        upstream.append(dict(path=path, bytes=len(raw), sha256=sha(raw)))
    figs = [
        "motivation_taxonomy.svg",
        "process_failure_changes.png",
        "process_outcome_changes.svg",
    ]
    paper = [
        dict(
            name=n,
            bytes=(LOCAL / n).stat().st_size,
            sha256=sha((LOCAL / n).read_bytes()),
        )
        for n in ["paper.html", *figs]
    ]
    dump(
        PROTO / "sources.lock.json",
        {
            "artifacts": {
                "upstream": f"https://huggingface.co/datasets/{ART_REPO}",
                "revision": ART_REV,
                "requested_revision": "a591095",
                "independent_official_tree_match": {
                    "endpoint": official_url,
                    "verified_files": len(files),
                },
                "license": "CC BY 4.0",
                "attribution": "Yinxi Li et al., FINDER",
                "transport": part["hf_transport"],
                "retrieved_utc": part["completed_utc"],
                "integrity": "Every allowed payload matched pinned tree byte count and Git blob SHA-1; independent SHA-256 recorded.",
                "files": files,
            },
            "code": {
                "upstream": UPSTREAM,
                "commit": FINDER_REV,
                "license": "CC BY 4.0 (repository LICENSE)",
                "retrieved_utc": code_part["completed_utc"],
                "files_consulted_git_blob_bytes": upstream,
            },
            "question_ids": {
                "upstream": f"https://huggingface.co/datasets/{BCP_REPO}",
                "revision": BCP_REV,
                "license": "MIT (dataset card)",
                "attribution": "Tevatron / BrowseComp-Plus",
                "transport": id_part["hf_transport"],
                "retrieved_utc": id_part["completed_utc"],
                "selected_column": "query_id",
                "bytes_fetched": sum(x["bytes"] for s in receipts for x in s["ranges"]),
                "receipt_note": "SHA-256 over each HTTP 206 payload. Full-object digests are upstream LFS values, not a claim of full-file verification.",
                "combined_ids_sha256": sha(
                    canonical(read(LOCAL / "official_ids.json"))
                ),
                "shards": receipts,
            },
            "paper": {
                "url": PAPER,
                "version": "2611.35455v1",
                "license": "CC BY 4.0 (arXiv abstract license)",
                "figures_url_prefix": "https://arxiv.org/html/2611.35455v1/",
                "files": paper,
                "retrieved_utc": code_part["completed_utc"],
            },
            "reference": {
                "benchmark_code": "https://github.com/texttron/BrowseComp-Plus",
                "original_evaluation_configuration": "vendored copy in pinned FINDER commit",
                "other_runs_catalog": "https://huggingface.co/datasets/Tevatron/browsecomp-plus-runs",
            },
            "runtime": {
                "python": platform.python_version(),
                "platform": platform.system(),
                "packages": {
                    k: importlib.metadata.version(k)
                    for k in ["requests", "pyarrow", "matplotlib", "numpy", "pillow"]
                },
            },
        },
    )


if __name__ == "__main__":
    main()
