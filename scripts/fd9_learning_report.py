"""Public proof of learning: event addresses and hashes, never case-specific source quotations."""

from collections import Counter

from common import jsonl, write
from fd9_common import (
    FD,
    A,
    R,
    digest,
    filehash,
    ledger_rows,
    read,
    source_seal,
    upstream,
)


def learning_tables():
    from fd9_citations import audit

    audit()
    reflections = []
    edits = []
    prov = []
    checkpoints = []
    batches = []
    request_ids = {r["id"] for r in ledger_rows()}
    states = {}
    for kind in ("compare", "reflect"):
        hashes = read(FD / "system" / (kind + "-seal.json"))
        for ident, h in sorted(hashes.items()):
            r = read(FD / "learning" / (ident + ".json"))
            assert digest(r) == h
            raw = r["raw"]
            states[ident] = r
            reflections.append(
                {
                    "id": ident,
                    "role": kind,
                    "case": r["case"],
                    "success_run": r["pair"]["success"],
                    "failure_run": r["pair"]["failure"],
                    "input_sha256": r["input_sha256"],
                    "fee_receipts": sorted(
                        request_ids.intersection((ident, ident + "-technical"))
                    ),
                    "model_verification_label": raw.get("verification")
                    if raw.get("verification")
                    in ("observed_only", "executed_check", "not_verified")
                    else None,
                    "additional_verification_actions_executed": 0,
                    "output_sha256": digest(raw),
                    "private_record_sha256": h,
                    "admitted": r["admit"],
                    "grounded_both_sides": r["grounded"],
                    "response_state": raw.get("status")
                    if raw.get("status") in ("ok", "unknown", "no_insight")
                    else None,
                    "stage": raw.get("stage")
                    if raw.get("stage") in ("FIND", "VERIFY", "DECIDE")
                    else None,
                    "model_field_hashes": {
                        k: digest(raw[k])
                        for k in sorted(raw)
                        if k
                        in (
                            "observation",
                            "common_preconditions",
                            "first_field",
                            "alternative",
                            "condition",
                            "action",
                            "why",
                            "do_not_apply_if",
                            "falsifier",
                            "alternative_explanations",
                        )
                    },
                    "witnesses": r["verified_witnesses"],
                    "coverage_events": r["coverage"],
                    "verification": r["verification"],
                    "reason": r["reason"],
                }
            )
    jsonl(R / "reflections.redacted.jsonl", reflections)
    for p in sorted((FD / "checkpoints").glob("batch-*.json")):
        cp = read(p)
        checkpoints.append(digest(cp))
        proposal = read(FD / "learning" / f"curate-{cp['step']:03}.json")
        paid_id = f"curate-b{cp['step']:03}"
        batches.append(
            {
                "batch": cp["step"],
                "reflection_ids": cp["reflection_ids"],
                "checkpoint_sha256": digest(cp),
                "before_sha256": cp["before_sha256"],
                "after_sha256": cp["after_sha256"],
                "input_sha256": proposal["input_sha256"],
                "model_output_sha256": digest(proposal["raw"]),
                "fee_receipts": sorted(
                    request_ids.intersection((paid_id, paid_id + "-technical"))
                ),
                "proposed_records": len(cp["decisions"]),
                "accepted_edits": len(cp["native_ops"]),
                "no_change": cp["before_sha256"] == cp["after_sha256"],
            }
        )
        assert not any(
            ident not in states or not states[ident]["admit"]
            for ident in cp["reflection_ids"]
        )
        native = iter(cp["native_ops"])
        for decision in cp["decisions"]:
            row = {
                "batch": cp["step"],
                "index": decision["index"],
                "op": decision["op"]
                if decision["op"] in ("ADD", "MODIFY", "DELETE")
                else "invalid",
                "applied": decision["applied"],
                "proposal_sha256": decision["proposal_sha256"],
                "batch_before_sha256": cp["before_sha256"],
                "batch_after_sha256": cp["after_sha256"],
                "sources": [
                    s for s in decision["sources"] if isinstance(s, str) and s in states
                ],
                "reason_sha256": digest(decision["reason"]),
            }
            if decision["applied"]:
                v = next(native)
                row.update(
                    {
                        "id_before": v["bullet_id_before"],
                        "id_after": v["bullet_id_after"],
                        "native_op": v["op"],
                        "stage": v["section"],
                        "content_before_sha256": digest(v["content_before"])
                        if v["content_before"]
                        else None,
                        "content_after_sha256": digest(v["content_after"])
                        if v["content_after"]
                        else None,
                        "reason": "upstream_edit_accepted",
                    }
                )
            else:
                reason = decision["reason"]
                row["reason"] = (
                    reason
                    if reason
                    in (
                        "missing_batch_source",
                        "invalid_operation",
                        "invalid_content",
                        "instance_identifier",
                        "source_answer",
                        "verbatim_question",
                        "exact_query",
                        "document_id",
                    )
                    else "upstream_validation_or_capacity"
                )
            edits.append(row)
        assert next(native, None) is None
    jsonl(R / "curator_edits.redacted.jsonl", edits)
    jsonl(R / "curator_batches.jsonl", batches)
    upstream()
    from search_ttl.experience.staged_playbook import StagedPlaybook

    book = StagedPlaybook.from_text((A / "L.md").read_text(encoding="utf8"))
    final = read(FD / "learning/curated.json")
    assert checkpoints == final["batch_hashes"]
    lines = [
        "# 模型从学习题得到的经验",
        "",
        f"整理器接纳了 {sum(r['admitted'] for r in reflections)} 份反思，完成 {len(checkpoints)} 批顺序编辑。实际注入文本见[冻结手册](../../assets/fd9/L.md)。下表的支持题数按独立学习题去重。",
        "",
        "| 条目 | 阶段 | 来源题 | 来源反思 |",
        "|---|---|---|---|",
    ]
    for section in book.list_sections():
        for b in book.read_section(section.name):
            ids = final["provenance"][b.bullet_id]
            cases = sorted({states[i]["case"] for i in ids})
            v = {
                "bullet": b.bullet_id,
                "stage": section.name,
                "content_sha256": digest(b.content),
                "reflection_ids": ids,
                "source_cases": cases,
                "independent_source_cases": len(cases),
                "singleton": len(cases) == 1,
                "source_events": sorted(
                    {w["event"] for i in ids for w in states[i]["verified_witnesses"]}
                ),
                "applicability_validation": "actual source-side paired observations; no new hypothetical query credited as executed",
            }
            prov.append(v)
            lines.append(
                f"| {b.bullet_id} | {section.name} | {', '.join(cases)} | {', '.join(ids)} |"
            )
    if not prov:
        lines.append("| 无新增条目 | — | — | — |")
    lines.extend(
        ["", "来源数刻画一条经验的来历。它能否帮助新题，由四组首次执行另行检验。", ""]
    )
    jsonl(R / "experience_provenance.jsonl", prov)
    write(R / "learned_experience.md", "\n".join(lines))
    return {
        "eligible_pairs": len(source_seal()["pairs"]),
        "grounded_reflections": sum(r["admitted"] for r in reflections),
        "final_bullets": len(prov),
        "singletons": sum(x["singleton"] for x in prov),
        "batches": len(checkpoints),
        "edits_applied": sum(r["applied"] for r in edits),
        "edits_rejected": sum(not r["applied"] for r in edits),
        "edits_by_kind": dict(Counter(r["op"] for r in edits if r["applied"])),
        "final_asset_sha256": filehash(A / "L.md"),
    }
