"""Seal a reader's answer-blind support verdict and its exact public locators."""

import re

from common import read, sha
from fd3_inspect import doc_key
from fd4_history import history
from fd4_http import save
from fd4_paths import FD, iso


def locate(case, receipt, rank=1, pattern=None):
    root = history(case) if "-O-" in receipt or "-M-" in receipt else FD
    data = read(root / "retrievals" / (receipt + ".json"))
    if "docs" in data:
        d = data["docs"][rank - 1]
        value, did = d["snippet"], d["docid"]
    else:
        value, did = data["result"]["text"], data["result"]["docid"]
    begin, end = 0, len(value)
    if pattern is not None:
        m = re.search(pattern, value, re.IGNORECASE | re.DOTALL)
        if m is None:
            raise ValueError("Evidence pattern does not match " + receipt)
        begin, end = m.span()
    return {
        "receipt": receipt,
        "rank": rank if "docs" in data else None,
        "page": data.get("result", {}).get("page"),
        "doc": doc_key(did),
        "window_sha256": sha(value.encode()),
        "utf8_byte_range": [len(value[:begin].encode()), len(value[:end].encode())],
    }


def seal(case, arm, level, necessary, first, summary, other=()):
    p = FD / "review" / (case + "-" + arm + ".blind.json")
    record = {
        "case": case,
        "arm": arm,
        "level": level,
        "necessary": necessary,
        "first": first,
        "evidence": summary,
        "locators": list(other),
        "frozen_utc": iso(),
    }
    if p.exists():
        old = read(p)
        if {k: v for k, v in old.items() if k != "frozen_utc"} != {
            k: v for k, v in record.items() if k != "frozen_utc"
        }:
            raise ValueError("A sealed support label cannot be overwritten")
        return old
    if (FD / "scoring" / (case + "-" + arm + ".judgment.json")).exists():
        raise ValueError("Support must precede scoring")
    save(p, record)
    return record
