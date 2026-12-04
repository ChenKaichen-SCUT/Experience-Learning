"""Reviewer-only source inspection, with separate source byte, character and token coordinates."""

import re
from bisect import bisect_left, bisect_right

from common import jsonl
from fd4_tools import reader
from fd8_common import (
    FD,
    LOCAL,
    ROOT,
    P,
    R,
    array,
    digest,
    filehash,
    lock,
    norm,
    read,
    sha,
    time_lock,
)
from fd8_history import windows


def prepare_review():
    from fd7_visibility import anchors

    known = anchors()
    corpus, _ = reader()
    audit = array(ROOT / "reports/fd5/visibility_audit.redacted.jsonl")
    rows = {}
    for c, s in read(FD / "blind/sources.json").items():
        intent = read(FD / "blind" / (c + ".json"))
        base = read(FD / "cases" / (c + ".boundary.json"))
        goldfile = LOCAL / s["stage"] / "scoring" / (c + ".gold.json")
        gold = read(goldfile)["target"].strip()
        lock(FD / "scoring" / (c + ".gold.json"), {"target": gold})
        win = windows(base)
        docs = []
        for did in intent["review"]:
            text = corpus.get(did)
            texts = [(v[1], v[2], v[3]) for v in win if v[0] == did]
            candidates = []

            def add(
                a, b, origin, *, candidates=candidates, text=text, texts=texts, win=win
            ):
                if (
                    a >= 0
                    and b > a
                    and not any(r["chars"] == [a, b] for r in candidates)
                ):
                    q = text[a:b]
                    candidates.append(
                        {
                            "chars": [a, b],
                            "text": q,
                            "origin": origin,
                            "prefix_same_doc": any(
                                norm(q) in norm(sn) for sn, _, _ in texts
                            ),
                            "prefix_any": any(
                                norm(q) in norm(sn) for _, sn, _, _ in win
                            ),
                        }
                    )

            for dh, mark, _ in known.get(c, []):
                if digest(did) == dh:
                    a = text.casefold().find(mark.casefold())
                    if a < 0:
                        m = re.search(
                            r"\s+".join(re.escape(x) for x in mark.split()),
                            text,
                            flags=re.IGNORECASE,
                        )
                        if m:
                            add(*m.span(), "certified")
                    else:
                        add(a, a + len(mark), "certified")
            for ar in audit:
                if (
                    ar["case"] != c
                    or not ar["located_passages"]
                    or ar["source_sha256"] != sha(text.encode())
                ):
                    continue
                for z in ar["located_passages"]:
                    a, b = z["source_char_range"]
                    assert sha(text[a:b].encode()) == z["passage_sha256"]
                    add(a, b, "prior_passage")
            if gold:
                hits = list(re.finditer(re.escape(gold), text, flags=re.IGNORECASE))
                # Offer evaluator a bounded, deterministic shortlist. Unexamined alternatives remain unknown.
                for match in hits[:5]:
                    a, b = match.span()
                    add(max(0, a - 65), min(len(text), b + 70), "literal_candidate")
            docs.append(
                {
                    "doc": did,
                    "source_sha256": sha(text.encode()),
                    "chars": len(text),
                    "candidates": candidates,
                    "window_gold_literal": any(
                        norm(gold) in norm(sn) for _, sn, _, _ in win
                    ),
                    "sample": text[:240],
                }
            )
        rows[c] = docs
    lock(FD / "reviewer/candidates.json", rows)
    print("Reviewer-only source inspections", sum(map(len, rows.values())), flush=True)


def freeze_review():
    choices = read(FD / "reviewer/adjudication.json")
    all_docs = read(FD / "reviewer/candidates.json")
    corpus, tok = reader()
    private = {}
    pub = []
    for c, docs in all_docs.items():
        intent = read(FD / "blind" / (c + ".json"))
        base = read(FD / "cases" / (c + ".boundary.json"))
        win = windows(base)
        anns = choices[c]
        private[c] = []
        for idx, d in enumerate(docs):
            sel = anns.get(str(idx), {})
            did = d["doc"]
            text = corpus.get(did)
            assert d["source_sha256"] == sha(text.encode())
            offsets = tok(
                text,
                add_special_tokens=False,
                return_offsets_mapping=True,
                verbose=False,
            )["offset_mapping"]
            spans = []
            for item in sel.get("spans", []):
                if isinstance(item, int):
                    item = {"candidate": item, "role": "field"}
                z = d["candidates"][item["candidate"]]
                a, b = z["chars"]
                if "relative" in item:
                    a, b = a + item["relative"][0], a + item["relative"][1]
                span = text[a:b]
                assert span.strip()
                span_id = sha(span.encode())
                spans.append(
                    {
                        "role": item.get("role", "field"),
                        "text": span,
                        "sha256": span_id,
                        "chars": [a, b],
                        "bytes": [len(text[:a].encode()), len(text[:b].encode())],
                        "tokens": [
                            bisect_right([k[1] for k in offsets], a),
                            bisect_left([k[0] for k in offsets], b),
                        ],
                        "prefix": any(norm(span) in norm(sn) for _, sn, _, _ in win),
                        "origin": z["origin"],
                    }
                )
            kind = sel.get("kind", "ambiguous/unknown")
            if kind in ("hidden_required", "visible_required"):
                assert any(x["role"] == "field" for x in spans)
            obs = {
                "case": c,
                "instance": c + f"-{idx + 1}",
                "doc": did,
                "doc_sha256": digest(did),
                "kind": kind,
                "spans": spans,
                "included": did in intent["docs"],
                "source_sha256": d["source_sha256"],
                "n_chars": len(text),
                "n_bytes": len(text.encode()),
                "n_tokens": len(offsets),
                "n_lines": len(text.splitlines()),
                "longest_line_chars": max(map(len, text.splitlines()), default=0),
                "equivalent_other_window": sel.get("equivalent_other_window", False),
                "relations": sel.get("relations", "unknown"),
            }
            private[c].append(obs)
            pub.append(
                {k: v for k, v in obs.items() if k not in ("doc", "spans")}
                | {
                    "spans": [
                        {k: v for k, v in x.items() if k != "text"} for x in spans
                    ]
                }
            )
    lock(FD / "reviewer/witnesses.json", private)
    jsonl(R / "witness_inventory.redacted.jsonl", pub)
    time_lock(
        P / "review.lock.json",
        {
            "choices_sha256": filehash(FD / "reviewer/adjudication.json"),
            "oracle_sha256": filehash(FD / "reviewer/witnesses.json"),
            "pass_A_sha256": filehash(P / "blind_intents.lock.json"),
            "source_documents_checked": len(pub),
            "public_sha256": filehash(R / "witness_inventory.redacted.jsonl"),
            "known_anchors_unblinded": True,
        },
    )
    return private
