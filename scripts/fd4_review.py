"""Link the answer-blind human codes to actual query, window and historical grading receipts."""

from collections import Counter

from common import dump, jsonl, read, table
from fd4_audit import ORDER
from fd4_evidence import locate
from fd4_history import history
from fd4_paths import FD, REPORT, P

# Full-answer source is separate from target-identification clues.
FOLLOWUP = {
    "V01": (
        "O-s07",
        "O-s08; O-s12 again",
        "O-s01/r2",
        "姓名、学位与职业署名有交叉来源；母亲任教、童年事件及指定日职务未获相同支持。",
        "原版终答回到中性童年表述；同题修改版的解释继续把童年经历写成写作，两次姓名均对。",
    ),
    "V04": (
        "O-s01 (hypothesis)",
        "O-s02; O-s03",
        "O-s02/r4",
        "任教日期、署名、书名相互印证；窗口没有证实所提两项研究确为同作者。",
        "原版最初猜的具体年份后来放弃，人物识别成功；终答对两项研究的解释仍超出窗口。",
    ),
    "V03": (
        "O-s06",
        "O-s09",
        "O-s08/r4; O-s09/r1-3",
        "有场次、赛事和年份的真实记分卡；控球率和部分计数仍缺直接依据。",
        "半百条件后来纠正；终答把控球率写成确数而引文未给出。",
    ),
    "T01": (
        "O-s06 (ambiguous)",
        "O-s12; O-s14",
        "no sufficient identity relation",
        "校训和工程师资料各自存在，未合到一人及其表亲的笔名。",
        "下一轮技术截断，无法连接到终答错误。",
    ),
    "T02": (
        "none",
        "",
        "O-s02/r4",
        "书评中所问身份和姓名已经明确。",
        "另查作者背景没有改写原女佣身份，终答有直接出处。",
    ),
    "T03": (
        "O-s20 (school attached to actor); O-s12 ambiguous",
        "O-s21; O-s26; O-s47",
        "no complete link",
        "演员、校友、导演首作分别有来源，始终没有把学校对应的导演、摄影师首作、演员和剧名连起来。",
        "原版终答正确复述导演与学校、摄影师与首作，承认联系未核实后仍交错剧名；未观察到终答持续采纳演员就读该校。",
    ),
    "T04": (
        "none",
        "",
        "O-s02/r2 (school); O-s05/r2 (founders)",
        "回答另一名创办人所需的同公司身份有出处。",
        "先查一位创办人的背景能够区分另一位的姓名。",
    ),
    "T05": (
        "O-s13 (unverified quotation)",
        "",
        "O-s01/r1",
        "采访给出受训学校简称，查询中更长的逐字引语缺直接出处。",
        "正确识别学校；不能把更长的名字当成完整可见原话。",
    ),
    "T06": (
        "none",
        "",
        "O-s01/r1; O-s02/r1",
        "合约与成员变动两条材料独立点名该乐队。",
        "沿其他识别条件搜索后回到同一乐队。",
    ),
    "T07": (
        "no demonstrated switch of survey measure",
        "O-s12 to O-s13",
        "no visible awareness rate",
        "检索反复瞄准知晓率；赛事等识别线索能核实，调查数值不可见。",
        "原版终答给出另一题项的数字。没有实际查询证明模型在搜索时把问题改成那个题项。",
    ),
}


def analyze():
    coding = read(P / "relation_coding.json")
    outputs, stats = [], []
    for case in ORDER:
        root = history(case)
        fp, corr, first, missing, conclusion = FOLLOWUP[case]
        for record in coding["cases"][case]:
            arm, n, rank, status, before, sought, detail, later = record
            run = case + "-" + arm
            query = read(FD / "review" / (run + ".scan.json"))[n - 1]
            guide = read(root / "scoring" / (run + ".judgment.json"))
            out = (
                "unknown"
                if guide["correct"] is None
                else "correct"
                if guide["correct"]
                else "incorrect"
            )
            outputs.append(
                {
                    "qid_alias": case,
                    "run": run,
                    "outcome": out,
                    "decision_id": run + f"-t{query['turn']:02d}",
                    "query_id": query["receipt"],
                    "query_sha256": query["query_sha256"],
                    "role_before": before,
                    "role_sought": sought,
                    "source_window_locator": locate(case, query["receipt"], rank),
                    "interpretation": detail,
                    "drift_status": status,
                    "subsequent_correction": later,
                    "new_fact": detail,
                    "link_to_final_error": (
                        conclusion
                        if arm == "O"
                        else {
                            "V01": "姓名正确；最后解释仍把童年参与描述为创作，校史没有证明母亲任教。",
                            "V04": "人物正确；职位和书本署名有出处，两项研究同作者仍未充分核实。",
                            "V03": "赛事、场次和年份正确；部分附带数字仍无直接来源。",
                        }[case]
                    ),
                    "counterexample": {
                        "V01": "T03",
                        "V03": "T03",
                        "T03": "V01 / V03",
                        "T07": "T02",
                    }.get(case, "V01 / T07"),
                    "original_first_suspected": fp,
                    "original_next_correction": corr,
                    "original_first_relation": first,
                    "original_final_gap": missing,
                    "batch_queries_generated_together": True,
                }
            )
    jsonl(REPORT / "relation_observations.redacted.jsonl", outputs)
    source = read(REPORT / "historical_coverage.json")
    outcomes = {
        case: next(o["outcome"] for o in outputs if o["run"] == case + "-O")
        for case in ORDER
    }
    cases_by_out = {
        k: {c for c, v in outcomes.items() if v == k}
        for k in ("correct", "incorrect", "unknown")
    }
    for out, group in cases_by_out.items():
        relevant = [
            o for o in outputs if o["run"].endswith("-O") and o["qid_alias"] in group
        ]
        for label in sorted(
            {o["drift_status"] for o in outputs}
            | {"explicit_reassignment_or_misplaced_constraint"}
        ):
            allowed = (
                {"substitution", "misplaced_constraint"}
                if label.startswith("explicit_")
                else {label}
            )
            observed = sorted(
                {o["qid_alias"] for o in relevant if o["drift_status"] in allowed}
            )
            stats.append(
                {
                    "outcome": out,
                    "code": label,
                    "independent_original_questions": len(group),
                    "observed_questions": len(observed),
                    "aliases": " ".join(observed),
                    "detailed_original_states": len(relevant),
                }
            )
    table(REPORT / "relation_counts.csv", list(stats[0]), stats)
    states = {(r["run"], r["decision_id"]) for r in outputs}
    assert (
        20 <= len(states) <= 30
        and max(Counter(r.split("-")[0] for r, t in states).values()) <= 3
    )
    dump(
        REPORT / "review_coverage.json",
        {
            "independent_original": 10,
            "original_outcomes": {k: len(v) for k, v in cases_by_out.items()},
            "auxiliary_modified_runs": 3,
            "all_searches": source["searches"],
            "all_ranked_slots": source["returned_window_slots"],
            "search_batches": sum(r["search_batches"] for r in source["runs"]),
            "deep_read_states": len(states),
            "query_rows": len(outputs),
            "not_deep_read_batches": sum(r["search_batches"] for r in source["runs"])
            - len(states),
            "limit": "Single reviewer, retrospective FD3 familiarity. Full scan indexes all receipts. Detailed codes are state samples, not exhaustive frequencies of causal mechanisms.",
        },
    )
