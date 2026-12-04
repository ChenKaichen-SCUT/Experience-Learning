"""Select the first distinct, authenticated ordinary events per partition and category."""

import re
from common import LOCAL, sha
from fd6_cases import ledger, verified
from fd6_runner import _looks_like_final_answer
from fd7_cases import ledger6, wire6
from fd7_paths import FD, digest, immutable
from fd5_wire import BUDGET

CATEGORIES = (
    "visible_final",
    "empty_search",
    "visible_with_tools",
    "multi",
    "read",
    "near_budget",
)
EXCLUDED = {"F04", "F05", "N02", "T07", "T02", "F03", "N01", "F02"}


def candidates():
    for stage in ("fd3", "fd4", "fd5", "fd6"):
        db = ledger6() if stage == "fd6" else ledger(stage)
        accessor = wire6 if stage == "fd6" else lambda k, t: verified(stage, k, t)
        rows = []
        for k, r in db.items():
            hit = re.fullmatch(r"(.+)-[td](\d+)", k)
            if not hit or r["status"] != "ok":
                continue
            rid, turn = hit[1], int(hit[2])
            if set(rid.split("-")) & EXCLUDED or "guard" in rid:
                continue
            rows.append((rid, turn, k))
        for rid, t, k in sorted(rows):
            req = accessor(k, "request")
            resp = accessor(k, "response")
            ch = resp["choices"][0]
            m = ch["message"]
            calls = m.get("tool_calls") or []
            names = [v["function"]["name"] for v in calls]
            visible = bool((m.get("content") or "").strip())
            cats = []
            if (
                not calls
                and visible
                and _looks_like_final_answer(m["content"])
                and ch["finish_reason"] == "stop"
            ):
                cats.append("visible_final")
            elif calls:
                nextid = k[:-2] + f"{t + 1:02d}"
                if nextid not in db:
                    nextid = rid + "-close"
                if nextid not in db or db[nextid]["status"] != "ok":
                    continue
                w = req["messages"]
                nxt = accessor(nextid, "request")["messages"]
                if nxt[: len(w)] != w:
                    continue
                tail = nxt[len(w) :]
                if not tail or tail[0].get("role") != "assistant":
                    continue
                out = [x for x in tail[1:] if x["role"] == "tool"]
                if [x["tool_call_id"] for x in out] != [v["id"] for v in calls] or any(
                    x["content"] == BUDGET for x in out
                ):
                    continue
                if not visible and names == ["search"]:
                    cats.append("empty_search")
                if visible and not _looks_like_final_answer(m["content"]):
                    cats.append("visible_with_tools")
                if len(calls) > 1:
                    cats.append("multi")
                if "read_document" in names:
                    cats.append("read")
                if sum(x["role"] == "tool" for x in w) >= 45:
                    cats.append("near_budget")
            if not cats:
                continue
            wire = req["messages"]
            used = sum(x["role"] == "tool" and x["content"] != BUDGET for x in wire)
            if used > 50 or t > 50:
                continue
            yield {
                "wire": wire,
                "turns": t - 1,
                "used": used,
                "seen": [],
                "last": None,
                "searches": sum(
                    1
                    for x in wire
                    if x["role"] == "assistant"
                    for c in x.get("tool_calls") or []
                    if c["function"]["name"] == "search"
                ),
                "schemas": req["tools"],
                "fixed": resp,
                "origin": k,
                "stage": stage,
                "request_sha256": sha(
                    (LOCAL / stage / "http" / (k + ".request.json")).read_bytes()
                ),
                "response_file_sha256": sha(
                    (LOCAL / stage / "http" / (k + ".response.json")).read_bytes()
                ),
                "categories": cats,
            }


def choose():
    # Start with rare categories. Each chosen event can cover several compatible contracts.
    rows = list(candidates())
    used = set()
    partitions = {}
    public = []
    for group in ("development", "held"):
        selected = []
        for cat in (
            "visible_with_tools",
            "read",
            "near_budget",
            "multi",
            "empty_search",
            "visible_final",
        ):
            if any(cat in r["categories"] for r in selected):
                continue
            r = next(
                (
                    r
                    for r in rows
                    if (r["stage"], r["origin"]) not in used and cat in r["categories"]
                ),
                None,
            )
            if r:
                used.add((r["stage"], r["origin"]))
                selected.append(r)
        partitions[group] = [
            c for c in CATEGORIES if not any(c in r["categories"] for r in selected)
        ]
        for n, r in enumerate(selected, 1):
            alias = ("G" if group == "development" else "J") + str(n)
            immutable(FD / "guards" / (alias + ".json"), r)
            public.append(
                {
                    "alias": alias,
                    "partition": group,
                    "stage": r["stage"],
                    "origin_sha256": digest(r["origin"]),
                    "request_sha256": r["request_sha256"],
                    "response_file_sha256": r["response_file_sha256"],
                    "categories": r["categories"],
                    "prior_operations": r["used"],
                }
            )
    return public, partitions
