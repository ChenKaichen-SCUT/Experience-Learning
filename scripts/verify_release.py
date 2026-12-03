"""Verify the exact release boundary, local source projections and SHA-256 manifest."""

import argparse
import hashlib
import json
import re
import subprocess

from common import ART, LOCAL, PROTO, ROOT, canonical, dump, read, sha

REPORT_NAMES = """inventory.json reconciliation.md failure_counts.csv transitions.csv transition_by_family.csv
residual_profile.json experience_inventory.redacted.jsonl coverage_review.csv reason_review.redacted.jsonl
subtype_counts.csv qualitative_findings.md research_candidates.md next_step_proposal.md summary.md cost_summary.json
manifest.json paired_cases.redacted.jsonl figure_checks.csv config_checks.csv family_flows.csv
deepseek_pairs.png finder_failures.png""".split()
SCRIPT_NAMES = """analyze.py charts.py common.py coverage.py download_public.py lock_sources.py narrative_tables.py
normalize.py pairs.py verify_release.py""".split()
PROTOCOL_NAMES = """sources.lock.json analysis_plan.json schema_mapping.json reason_codebook.md paper_checks.json entry_notes.json""".split()
MANIFEST = "reports/fd0/manifest.json"
PUBLIC = {
    ".gitignore",
    ".gitattributes",
    "README.md",
    "requirements.txt",
    "project_state.json",
    "docs/FINDER_FAILURE_ANALYSIS_GUIDE.md",
    "tests/test_fd0.py",
}
PUBLIC.update("reports/fd0/" + s for s in REPORT_NAMES)
PUBLIC.update("scripts/" + s for s in SCRIPT_NAMES)
PUBLIC.update("protocol/fd0/" + s for s in PROTOCOL_NAMES)
SECRET = re.compile(
    rb"(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{25,}|hf_[A-Za-z0-9]{18,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|https://[^/\s:@]+:[^/\s@]+@)",
    re.I,
)
DIRECT_ID = re.compile(
    r'"(?:query_id|qid|gold_answer|prediction|reason_if_present)"\s*:\s*"(?:[0-9]+|[^"]{15,})"'
)
CANARY = re.compile(rb"browsecomp:[a-f0-9-]{32,}", re.I)
WORDS = re.compile(r"[a-z0-9]+(?:['-][a-z0-9]+)*", re.I)


def phrases(text):
    words = WORDS.findall(text.lower())
    for pos in range(len(words) - 11):
        yield hashlib.blake2s(
            " ".join(words[pos : pos + 12]).encode(), digest_size=16
        ).digest()


def protected_phrases():
    result = set()
    for p in (ART / "experience").glob("*/*"):
        result.update(phrases(p.read_text(encoding="utf8")))
    for p in (ART / "taxonomy").glob("*/*/*/details.json"):
        data = read(p)
        rows = sum(data.values(), []) if isinstance(data, dict) else data
        for row in rows:
            for k in ("reason", "error", "bullet_text", "title"):
                if isinstance(row.get(k), str):
                    result.update(phrases(row[k]))
    return result


def scan_public(path, data, forbidden):
    if path not in PUBLIC:
        raise ValueError("Unexpected publication path: " + path)
    if SECRET.search(data) or CANARY.search(data):
        raise ValueError("Credential or benchmark canary pattern: " + path)
    if path.endswith(".png"):
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(
            b"IEND\xaeB\x60\x82"
        ):
            raise ValueError("Invalid PNG envelope: " + path)
        return
    text = data.decode("utf-8-sig")
    if DIRECT_ID.search(text):
        raise ValueError("Protected raw field value: " + path)
    if any(h in forbidden for h in phrases(text)):
        raise ValueError("Verbatim protected source passage: " + path)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def tracked():
    return {p.decode() for p in git("ls-files", "-z").split(b"\0") if p}


def release_hashes(data):
    return {p: sha(b) for p, b in sorted(data.items()) if p != MANIFEST}


def verify_inputs():
    lock = read(PROTO / "sources.lock.json")
    from analyze import check_lock

    check_lock()
    if (
        sha(canonical(read(LOCAL / "official_ids.json")))
        != lock["question_ids"]["combined_ids_sha256"]
    ):
        raise ValueError("Official ID input mismatch")
    for entry in lock["paper"]["files"]:
        if sha((LOCAL / entry["name"]).read_bytes()) != entry["sha256"]:
            raise ValueError(
                "Reference paper or figure differs from first capture: " + entry["name"]
            )
    if read(LOCAL / "id_receipts.json") != lock["question_ids"]["shards"]:
        raise ValueError("Official ID range evidence differs")
    for p in (
        "api.txt",
        "api-example.txt",
        ".env",
        ".local/probe",
        ".venv/probe",
        "benchmark.parquet",
        "model.safetensors",
    ):
        if subprocess.run(
            ["git", "-C", str(ROOT), "check-ignore", "-q", "--", p]
        ).returncode:
            raise ValueError("Private path is not ignored: " + p)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write-manifest", action="store_true")
    p.add_argument(
        "--staged",
        action="store_true",
        help="Verify Git index bytes, not working-tree bytes",
    )
    p.add_argument(
        "--scan-staged-subset",
        action="store_true",
        help="Privacy-check an intermediate code/protocol commit",
    )
    args = p.parse_args()
    if args.write_manifest and (args.staged or args.scan_staged_subset):
        p.error("Manifest must be built from the working tree first")
    verify_inputs()
    names = tracked()
    if names - PUBLIC:
        raise ValueError("Index includes a non-release file")
    if args.scan_staged_subset:
        selected = names
    else:
        selected = PUBLIC - {MANIFEST} if args.write_manifest else PUBLIC
        if args.staged and names != PUBLIC:
            raise ValueError(
                "Missing files in release index: " + str(sorted(PUBLIC - names))
            )
    forbidden = protected_phrases()
    cached = args.staged or args.scan_staged_subset
    data = {
        p: (git("show", ":" + p) if cached else (ROOT / p).read_bytes())
        for p in sorted(selected)
    }
    for path, value in data.items():
        scan_public(path, value, forbidden)
    if args.scan_staged_subset:
        print("Index privacy scan passed:", len(data))
        return
    hashes = release_hashes(data)
    if args.write_manifest:
        manifest = dict(
            algorithm="SHA-256",
            scope="All public files except this self-referential manifest",
            script_versions={
                p: h for p, h in hashes.items() if p.startswith("scripts/")
            },
            files=hashes,
        )
        dump(ROOT / MANIFEST, manifest)
    else:
        manifest = json.loads(data[MANIFEST])
        if hashes != manifest["files"] or manifest["script_versions"] != {
            p: h for p, h in hashes.items() if p.startswith("scripts/")
        }:
            raise ValueError("Manifest mismatch")
    print(
        "Release verified:",
        len(hashes),
        "content hashes; protected text and credential checks passed.",
    )


if __name__ == "__main__":
    main()
