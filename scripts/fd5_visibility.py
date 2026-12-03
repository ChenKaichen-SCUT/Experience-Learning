"""An eight-minute, read-only human review of documents actually returned to the specified arm."""

import re
from bisect import bisect_right
from collections import Counter

from common import canonical, dump, jsonl, read, sha
from fd3_inspect import doc_key
from fd4_tools import reader
from fd5_audit import freeze_results, observations
from fd5_paths import FD, REPORT, epoch, iso, now

HISTORICAL = {"T07", "T03", "T02", "T04"}


def path(name):
    return FD / "analysis" / name


def read_seen(item):
    historic = item["case"] in HISTORICAL
    root = FD.parent / "fd3" if historic else FD
    assert item["receipt"].startswith(
        item["case"] + "-" + ("O" if historic else item["arm"]) + "-"
    )
    data = read(root / "retrievals" / (item["receipt"] + ".json"))
    if not 1 <= item["rank"] <= 5:
        raise ValueError("Search ranking required")
    doc = data["docs"][item["rank"] - 1]
    return str(doc["docid"]), doc["snippet"]


def shortlist(items):
    seal = freeze_results()
    if path("visibility_plan.json").exists():
        raise RuntimeError("Visibility shortlist already locked")
    if (
        len(items) > 18
        or max(Counter(i["case"] for i in items).values(), default=0) > 3
    ):
        raise ValueError("Document limit")
    if not HISTORICAL.issubset({i["case"] for i in items}):
        raise ValueError("Missing historical control")
    cited = set()
    for i in items:
        if (
            i["case"] not in HISTORICAL
            and i["case"] + "-" + i["arm"] not in seal["arms"]
        ):
            raise ValueError("Non-primary arm")
        did, _ = read_seen(i)
        key = (i["case"], did)
        if key in cited:
            raise ValueError("Repeated document")
        cited.add(key)
    dump(path("visibility_plan.json"), {"items": items, "locked_utc": iso()})


def open_checked():
    freeze_results()
    plan = read(path("visibility_plan.json"))
    state = path("visibility_start.json")
    if path("visibility_end.json").exists():
        raise ValueError("Full-document audit sealed")
    if not state.exists():
        dump(state, {"utc": iso()})
    start = epoch(read(state)["utc"])
    clock = lambda: now() - start
    corpus, tok = reader()
    records = []
    for i in plan["items"]:
        if clock() >= 480:
            break
        did, snippet = read_seen(i)
        full = corpus.get(did)
        if not full:
            raise ValueError("Empty corpus record")
        pages = (
            []
            if i["case"] in HISTORICAL
            else [
                o
                for o in observations(i["case"], i["arm"])
                if o["kind"] == "read" and o["did"] == did
            ]
        )
        # Canonical FD2 window is tokenizer.decode(first 512 ids); it may normalize whitespace relative to the source.
        offsets = tok(
            full, add_special_tokens=False, return_offsets_mapping=True, verbose=False
        )["offset_mapping"]
        boundary = offsets[511][1] if len(offsets) > 511 else len(full)
        token_ends = [b for _, b in offsets]
        matches = []
        for pattern in i.get("patterns", []):
            for m in list(re.finditer(pattern, full, re.IGNORECASE))[:6]:
                if clock() >= 480:
                    break
                a, b = max(0, m.start() - 130), min(len(full), m.end() + 185)
                matches.append(
                    {
                        "at": m.start(),
                        "start_source_token": bisect_right(token_ends, m.start()),
                        "span": [a, b],
                        "context": full[a:b],
                        "in_prefix": m.end() <= boundary,
                    }
                )
        row = {
            "case": i["case"],
            "arm": i["arm"],
            "receipt": i["receipt"],
            "rank": i["rank"],
            "doc": doc_key(did),
            "window_sha256": sha(snippet.encode()),
            "source_sha256": sha(full.encode()),
            "source_characters": len(full),
            "window_source_end": boundary,
            "returned_pages": [
                {
                    "receipt": o["receipt"],
                    "page": o["page"],
                    "sha256": sha(o["text"].encode()),
                }
                for o in pages
            ],
            "matches": matches,
            "private_prefix": snippet,
        }
        records.append(row)
    dump(path("visibility_private.json"), records)
    return [
        {k: v for k, v in r.items() if k not in ("private_prefix",)} for r in records
    ]


def finish(annotations):
    start = epoch(read(path("visibility_start.json"))["utc"])
    out = []
    for row in read(path("visibility_private.json")):
        key = row["receipt"] + "#" + str(row["rank"])
        annotation = annotations.get(key, {})
        public = {
            k: v for k, v in row.items() if k not in ("matches", "private_prefix")
        }
        if now() - start > 480:
            annotation = {}
        indices = annotation.get("matches", [])
        public["located_passages"] = [
            {
                "source_char_range": row["matches"][n]["span"],
                "start_source_token": row["matches"][n]["start_source_token"],
                "passage_sha256": sha(row["matches"][n]["context"].encode()),
                "in_prefix": row["matches"][n]["in_prefix"],
            }
            for n in indices
        ]
        public.update({k: v for k, v in annotation.items() if k != "matches"})
        public.setdefault("classification", "unverified")
        out.append(public)
    if path("visibility_end.json").exists():
        raise ValueError("Audit already closed")
    end = iso()
    dump(
        path("visibility_end.json"),
        {
            "utc": end,
            "elapsed_seconds": round(epoch(end) - start, 3),
            "docs": len(out),
            "capped_at_seconds": 480,
            "selection_sha256": sha(
                canonical(read(path("visibility_plan.json"))["items"])
            ),
        },
    )
    jsonl(REPORT / "visibility_audit.redacted.jsonl", out)
    return out
