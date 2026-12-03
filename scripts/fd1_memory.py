"""Map every published entry and all three scaffold sections to the reviewed states."""

from common import ART, PROTO, jsonl, read, sha
from fd1_sources import PLAN, PUBLIC


def main():
    original = ART / "experience/deepseek/finder.md"
    if sha(original.read_bytes()) != read(PLAN / "probe_plan.json")["manual_sha256"]:
        raise ValueError("Playbook changed")
    text = original.read_text(encoding="utf-8")
    summary = read(PROTO / "entry_notes.json")
    entries = summary["entries"] | summary["skeleton"]
    if len(summary["entries"]) != 16 or any("[" + k + "]" not in text for k in summary["entries"]):
        raise ValueError("Missing original entry")
    rows = []
    for group, review in read(PLAN / "memory_review.json").items():
        for k, original_note in entries.items():
            default = ["not_applicable", "not_covered", review["default_reason"]]
            applicable, coverage, why = review["matches"].get(k, default)
            behavior = "原始 FINDER 验证轨迹为零。该组外部历史不能判断手册采用。"
            if group == "linked_person" and k in ("VERIFY", "V-001"):
                behavior = "FINDER 实测 B、C 点名已见人物核关系；A 的两个调用均未带人名。与条目行为的对应不证明因果。"
            if group == "no_linked_person" and k in ("FIND", "F-007", "F-008"):
                behavior = (
                    "FINDER 在 D 继续按机构与其他条件找人，并加入待验证的名称；没有执行检索。"
                )
            rows.append(
                {
                    "state_group": group,
                    "research_question": review["question"],
                    "cases": review["cases"],
                    "condition": review["condition"],
                    "entry": k,
                    "entry_type": "fixed_scaffold" if k in summary["skeleton"] else "learned",
                    "original_condition_paraphrase": original_note[0],
                    "applicability": applicable,
                    "action_coverage": coverage,
                    "match_reason": why,
                    "tool_feasibility": "search(query) 可提出；本轮局部请求无可验证的同配置实时检索器。",
                    "original_finder_adoption": "unknown",
                    "actual_finder_behavior": behavior,
                    "probe_states": review["probe"],
                }
            )
    jsonl(PUBLIC / "memory_coverage.jsonl", rows)
    print(
        f"{len(entries)} manual/scaffold items x {len(rows) // len(entries)} state groups = {len(rows)} matches"
    )


if __name__ == "__main__":
    main()
