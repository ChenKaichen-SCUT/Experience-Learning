"""Freeze comparison, observed scopes and admission conditions before any new tool comparison."""

from experiment_runtime.scheduler import publish_bytes
from fd8_common import (
    ARMS,
    FD,
    READERS,
    ROOT,
    P,
    filehash,
    read,
    sha,
    time_lock,
)
from fd8_witness import freeze_review


def freeze():
    w = freeze_review()
    m = read(FD / "blind/sources.json")
    from fd1_sources import verified_splits

    ids = {sha(q.encode()): q for q in verified_splits()["validation"]}

    def key(c):
        return sha(("FD8-v1|local|" + ids[m[c]["qid_sha256"]]).encode())

    fixed = ["F03", "N01", "T02"]
    pool = sorted(set(w) - set(fixed) - {"T07"}, key=key)
    category = {c: w[c][0]["kind"] for c in w}
    extra = [c for c in pool if category[c] == "hidden_required"][:2]
    for kind in ("partial_only", "visible_required"):
        for c in pool:
            if len(extra) >= 2:
                break
            if c not in extra and category[c] == kind:
                extra.append(c)
    bound = next(
        (
            c
            for c in pool
            if c not in extra
            and category[c] in ("visible_required", "not_in_selected_docs")
        ),
        None,
    )
    cases = fixed + extra + ([bound] if bound else [])
    time_lock(
        P / "local_plan.json",
        {
            "cases": cases,
            "categories": {c: category[c] for c in cases},
            "arms": list(READERS),
            "operations": 6,
            "decisions": 6,
            "no_new_search": True,
            "bundle_trigger": "First hash-ranked failed natural invocation/feedback with same-tool blind non-oracle field coverage, plus a same-tool success; rerun each +-original frozen tool experience, max four.",
        },
    )
    paths = [
        "sources.lock.json",
        "assets.lock.json",
        "price_snapshot.json",
        "history.lock.json",
        "audit_selection.json",
        "blind_intents.lock.json",
        "review.lock.json",
        "argument_policy.md",
        "review_rules.md",
        "local_plan.json",
        "new_queue.json",
    ]
    time_lock(
        P / "plan.json",
        {
            "base": "9bbf19ef257aeae3743d6ccd3c426b8c0199e2b9",
            "inputs": {n: filehash(P / n) for n in paths},
            "core": 8,
            "reserve": 4,
            "arm_order": list(ARMS),
            "local_count": len(cases),
            "fresh_operations": 50,
            "fresh_decisions": 50,
            "budget_final": 1,
            "provider_max_output": 393216,
            "top_p": 0.95,
            "reasoning_effort": "low",
            "thinking": "enabled",
            "global_API": 4,
            "grader": 2,
            "branches": 4,
            "sessions": 2,
            "retrievers": 1,
            "search_batch": 1,
            "roles": "No learning. Extra paired text only by registered trigger.",
            "unknown": "No paid replay on ambiguous transport; complete ordinary visible responses only.",
            "technical": "Original physical context; no custom compression, exhausted transport/context is unknown. No answer-dependent retries.",
            "exposure": "Fixed study only, direct per-request account reservation; no recharge.",
            "decision": "Repeated = at least two different non-source questions. H strong baseline; recommend pause unless repeated, attributable actionable generalization evidence.",
            "scope": "Independent validation only. No FD9.",
        },
    )
    for name in ["plan.json", "new_queue.json"]:
        publish_bytes(
            FD
            / "protocol"
            / ("sample_manifest.redacted.json" if name == "new_queue.json" else name),
            (P / name).read_bytes(),
        )
    publish_bytes(
        FD / "protocol/prompts/support.txt",
        (ROOT / "protocol/fd7/prompts/support.txt").read_bytes(),
    )
    print("Registered", len(w), "historical questions and", cases, flush=True)
