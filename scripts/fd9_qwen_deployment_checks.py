"""Rebuild engineering inputs from pinned local archives before starting a new private study."""

import hashlib
import subprocess
import sys

from fd9_qwen_common import (
    LOCAL,
    ORIGINAL,
    ROOT,
    WORK,
    digest,
    dump,
    filehash,
    host,
    read,
)

ARCHIVES = {
    2: "ce7bc89c76c2e0d80dc89ab389d057d3d0c00e18",
    3: "100abda21181d2b0bf63d16f61368309cec31f8a",
    4: "fec472df0915a04d4d314a6b81753fb324c7d836",
    5: "40b23489898e03b6df59c29984cdb2f028b59454",
    6: "3a2d311e118311deb076f0d84986830ec26018c5",
    7: "c0742bb6e326976e1e8b40cc70e7d954ea0f67d9",
    8: "2aab5e56aad9312dd8f8a16158c991c02db4695a",
}


def verify_archives():
    import json
    from fd9_checkpoint import verify

    verify()
    out = {}
    for stage, revision in ARCHIVES.items():

        def blob(path):
            return subprocess.check_output(
                ["git", "show", revision + ":" + path], cwd=ROOT
            )

        manifest = blob(f"reports/fd{stage}/manifest.json")
        files = json.loads(manifest)["files"]
        mismatches = [
            k
            for k, h in files.items()
            if hashlib.sha256(blob(k)).hexdigest()
            != (h["sha256"] if isinstance(h, dict) else h)
        ]
        if mismatches:
            raise ValueError(
                f"Archived FD{stage} files differ at their publication: {mismatches}"
            )
        out[str(stage)] = {
            "revision": revision,
            "files": len(files),
            "mismatches": [],
            "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        }
    return dump(WORK / "system/archive-verification.json", out)


def verify_retrieval_inputs():
    from fd9_qwen_release import hashfile

    f = ORIGINAL / "sources.lock.json"
    items = read(f)["resources"]
    measured = 0
    for v in items:
        p = LOCAL / "fd2/data" / v["resource"]
        assert p.stat().st_size == v["bytes"] and hashfile(p) == v["sha256"], v[
            "resource"
        ]
        measured += v["bytes"]
    return dump(
        WORK / "system/retrieval-sources.json",
        {
            "verified_files": len(items),
            "bytes": measured,
            "original_lock_sha256": filehash(f),
            "resources_sha256": digest(items),
        },
    )


def guards():
    saved = WORK / "system/router-guards-v1.json"
    if not saved.is_file():
        code = "from fd9_qwen_common import hermetic; hermetic(); from verify_parallel_runtime import main; main()"
        subprocess.run(
            [sys.executable, "-c", code, "guards", "--output", str(saved)],
            check=True,
            cwd=ROOT,
        )
    rows = read(saved)["guards"]
    assert len(rows) == 24 and all(v["same_as_reference"] for v in rows)


def cpu_generation():
    from fd9_qwen_model import default_config, serve
    from fd9_qwen_retrieval import watch_sample

    saved = WORK / "system/cpu-answer.json"
    if saved.exists():
        assert read(saved)["visible_4"]
        return
    with serve(default_config(), "diagnostic-cpu") as (backend, info):
        resp = backend.generate(
            "format",
            "qwen-engineering-cpu-arithmetic",
            [
                {
                    "role": "user",
                    "content": "What is two plus two? Reply with the numeral only.",
                }
            ],
            phase="preflight",
            probe_max=512,
        )
        ch = resp["choices"][0]
        result = {
            "visible_4": (ch["message"].get("content") or "").strip() == "4",
            "finish": ch["finish_reason"],
            "load_seconds": info["load_s"],
            "sample": watch_sample(),
        }
        dump(saved, result)
        assert result["visible_4"] and result["finish"] == "stop"


if __name__ == "__main__":
    with host():
        verify_archives()
        verify_retrieval_inputs()
        guards()
        cpu_generation()
    print(
        "Historical archives, installed retrieval files, 24 router cases and CPU generation verified"
    )
