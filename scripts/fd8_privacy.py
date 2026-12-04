"""Scan the FD8 release for protected benchmark content and private wire material without printing it."""

import argparse
import json
import re

from fd8_common import FD, ROOT, R, filehash, read, time_lock
from fd8_release import existing, verify


def audit():
    questions = {read(f)["question"] for f in (FD / "cases").glob("*.input.json")}
    answers = {read(f)["target"].strip() for f in (FD / "scoring").glob("*.gold.json")}
    private = set()
    for f in (FD / "http").glob("*.response.json"):
        for ch in read(f).get("choices", []):
            reasoning = (ch.get("message") or {}).get("reasoning_content") or ""
            if len(reasoning) > 160:
                private.add(reasoning[:144])
    excerpts = set()
    for ds in read(FD / "reviewer/witnesses.json").values():
        for d in ds:
            for w in d["spans"]:
                if len(w["text"]) > 100:
                    excerpts.add(w["text"][:100])
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
    probes = {
        key,
        *questions,
        *private,
        *excerpts,
        *(v for v in answers if len(v) > 12),
    }
    patterns = [s.encode() for s in probes] + [
        json.dumps(s, ensure_ascii=False)[1:-1].encode() for s in probes
    ]
    pattern = re.compile(
        b"|".join(
            re.escape(p) for p in sorted(set(patterns), key=len, reverse=True) if p
        )
    )
    files = {*existing(), "reports/fd8/manifest.json"}
    for name in files:
        p = ROOT / name
        if p.is_file() and pattern.search(p.read_bytes()):
            raise ValueError("Private bytes in " + name)
    return {
        "public_files": len([f for f in files if (ROOT / f).exists()]),
        "questions": len(questions),
        "long_gold_fields": sum(len(s) > 12 for s in answers),
        "private_response_prefixes": len(private),
        "long_source_passages": len(excerpts),
        "credential_checked": True,
        "confirmed_hits": 0,
    }


def close():
    requests, new, local = verify()
    privacy = audit()
    costs = read(R / "cost_summary.json")
    assert requests == costs["total"]["requests"] and not costs["unsettled_ids"]
    return time_lock(
        FD / "system/closed.json",
        {
            "paid_requests": requests,
            "fresh_runs": new,
            "local_runs": local,
            "manifest_sha256": filehash(R / "manifest.json"),
            "privacy": privacy,
            "next_stage_authorized": False,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("audit", "close"), default="audit", nargs="?"
    )
    print(close() if parser.parse_args().action == "close" else audit())
