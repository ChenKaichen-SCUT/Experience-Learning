"""Scan public files and all outgoing git blobs without logging any detected private bytes."""

import json
import re
import subprocess
from fd7_release import paths
from fd7_paths import BASE, FD, PRIOR, LOCAL, ROOT, read


def audit(history=True):
    files = paths()
    secret = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip().encode()
    questions = {read(p)["question"] for p in (FD / "cases").glob("*.input.json")}
    targets = {read(p)["target"] for p in (FD / "scoring").glob("*.gold.json")}
    points = set()
    wires = (
        list((FD / "http").glob("*.response.json"))
        + [
            LOCAL / "fd5/http" / name
            for name in ["F04-B-t17.response.json", "F05-B-t05.response.json"]
        ]
        + [PRIOR / "http/new-N02-P-d36.response.json"]
    )
    for p in wires:
        body = read(p)
        for ch in body.get("choices", []):
            private = (ch.get("message") or {}).get("reasoning_content") or ""
            if len(private) > 104:
                points.add(private[:100])
    probes = [secret]
    for q in questions:
        probes.extend([q.encode(), json.dumps(q, ensure_ascii=False)[1:-1].encode()])
    for s in points:
        probes.extend([s.encode(), json.dumps(s, ensure_ascii=False)[1:-1].encode()])
    # Search all byte sequences in a single compiled expression; cleartext tokens never leave this process.
    pattern = re.compile(b"|".join(re.escape(p) for p in set(probes) if p))

    def check(name, b):
        if pattern.search(b):
            raise ValueError("Private bytes in " + name)
        if name.startswith(("assets/fd7/", "patches/fd7/")):
            low = b.decode("utf8").casefold()
            if any(g.casefold() in low for g in targets if len(g.strip()) > 12):
                raise ValueError("Private field in reusable asset")

    for f in files:
        check(f.relative_to(ROOT).as_posix(), f.read_bytes())
    checked = set()
    if history:
        cmd = ["git", "rev-list", "--objects", BASE + "..HEAD"]
        for row in subprocess.check_output(
            cmd, cwd=ROOT, text=True, encoding="utf8"
        ).splitlines():
            obj, sep, name = row.partition(" ")
            if not sep or obj in checked:
                continue
            typ = subprocess.check_output(
                ["git", "cat-file", "-t", obj], cwd=ROOT
            ).strip()
            if typ != b"blob":
                continue
            assert (
                not name.startswith((".local/", "vendor/"))
                and "api.txt" != name
                and not name.endswith((".sqlite", ".safetensors", ".pkl", ".bin"))
            )
            check(
                name,
                subprocess.check_output(["git", "cat-file", "blob", obj], cwd=ROOT),
            )
            checked.add(obj)
    return {
        "public_files_scanned": len(files),
        "all_outgoing_blobs_scanned_at_check": len(checked),
        "exact_questions": len(questions),
        "private_response_prefixes": len(points),
        "credential_checked": True,
        "confirmed_hits": 0,
    }
