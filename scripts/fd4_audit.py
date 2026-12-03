"""Reconstruct all actual FD2/FD3 search batches without opening predictions, grades or reasoning."""

import re

from common import canonical, dump, read, sha
from fd3_inspect import doc_key
from fd4_history import history, old_rows
from fd4_paths import FD, REPORT, P, iso

ORDER = ("V01", "V04", "V03", "T01", "T02", "T03", "T04", "T05", "T06", "T07")
FIELDS = {
    "V01": "求编剧兼制片人姓名。本人获戏剧写作硕士，生于指定年代，九岁时参与第一部戏；母亲任教授的大学在指定时段成立；本人在指定日期有电视剧编剧及顾问制片职务。",
    "V04": "求同年出版一本书、发表学会文章并获学院讲师职位的作者姓名；学会成立六十年后发布该文；学院获特许状及出版社创立各有年代限制；文中两项研究有相同作者。",
    "V03": "求同一场球赛的场次、赛事和年份。核对胜负双方的得分、胜队其余击球手合计、败队最高分选手控球百分比及掷币、两队打满轮次、得分率差、胜队最高分者的击球表现和他使两人出局、末球出局及全场个位数者。",
    "T01": "求指定作者的笔名。出生地与年代、首书对应龙卷风年份、去世年代属于本人；大学校训、工科教学和校长经历属于其已故表亲。",
    "T02": "求指定年份书评中一位女佣的名字；年份、段落、囚禁故事和作者的家庭及文章线索帮助辨认指定评论。",
    "T03": "求由某演员出演标题角色的电视剧名称。该演员也出演某摄影指导作为摄影指导的首部电影；执导该片的人就读过题定英国学校。",
    "T04": "求受创投支持的金融科技公司另一名联合创办人的全名；取得学位及曾在被收购企业任职的经历属于其中一名创办人。退欧年份、三校合并、收购方创立年份用于辨认。",
    "T05": "求艺术家在指定年月访谈中说自己受训的学校；两种职业角色、奖项、作品发行、家乡及访谈评论用于定位采访与当事人。",
    "T06": "求乐队名称；成立于美国大选前一年、截至指定年发布三张专辑、签约不久回购合约、两位创始成员在十周年离开；从主唱少年时代起合奏。",
    "T07": "求指定晚间文章中美国人知晓某记忆现象的百分比。人物生平、体育赛事和年份用于辨认命名；知晓、经历、拼写或赞同是不同测量项。",
}
TERMS = {
    "V01": r"first play|mother|professor|consulting producer|dramatic writing",
    "V04": r"lecturer|press|author|charter|research",
    "V03": r"control|runs|toss|wickets|match",
    "T01": r"pen name|pseudonym|chancellor|cousin|tornado",
    "T02": r"maid|captive|captor|review",
    "T03": r"cinematograph|director of photography|wellington college|directorial debut|first feature|title role",
    "T04": r"co.?found|merged|universit|acqui",
    "T05": r"train|eclectic|social media|school|award",
    "T06": r"contract|founding|record label|independen",
    "T07": r"aware|heard of|familiar|percent|%",
}


def scan():
    path = P / "relation_fields.json"
    if not path.exists():
        dump(
            path, {"question_only": FIELDS, "frozen_utc": iso(), "review_order": ORDER}
        )
    elif read(path)["question_only"] != FIELDS:
        raise ValueError("Question relation table differs")
    all_runs = []
    for case in ORDER:
        root = history(case)
        q = read(root / "runs" / (case + ".input.json"))["question"]
        dump(
            FD / "review" / (case + ".question.json"),
            {"question": q, "fields": FIELDS[case]},
        )
        for arm in ("O", "M") if case.startswith("V") else ("O",):
            events = []
            searches = [
                r
                for r in old_rows(root, "search")
                if r.get("case") == case and r.get("arm") == arm
            ]
            for s in searches:
                f = root / "retrievals" / (s["id"] + ".json")
                data = read(f)
                assert sha(data["tool_str"].encode()) == s["visible_sha256"]
                assert (
                    sha(data["query"].encode()) == s["query_sha256"]
                    and len(data["docs"]) == 5
                )
                windows = []
                for rank, d in enumerate(data["docs"], 1):
                    snippet = d["snippet"]
                    lines = [l.strip() for l in snippet.splitlines() if l.strip()]
                    title = next(
                        (
                            l[6:].strip()
                            for l in lines
                            if l.lower().startswith("title:")
                        ),
                        "",
                    )
                    m = re.search(TERMS[case], snippet, re.IGNORECASE)
                    anchor = max(0, m.start() - 35) if m else 0
                    windows.append(
                        {
                            "rank": rank,
                            "doc": doc_key(d["docid"]),
                            "window_sha256": sha(snippet.encode()),
                            "title": title,
                            "excerpt": snippet[anchor : anchor + 160],
                            "text": snippet,
                        }
                    )
                assert [w["window_sha256"] for w in windows] == s["windows"]
                events.append(
                    {
                        "receipt": s["id"],
                        "turn": s["turn"],
                        "query_sha256": s["query_sha256"],
                        "query": data["query"],
                        "windows": windows,
                    }
                )
            rid = case + "-" + arm
            dump(FD / "review" / (rid + ".scan.json"), events)
            decision_ids = sorted({e["turn"] for e in events})
            all_runs.append(
                {
                    "case": case,
                    "run": rid,
                    "searches": len(events),
                    "window_slots": 5 * len(events),
                    "search_batches": len(decision_ids),
                    "private_scan_sha256": sha(canonical(events)),
                }
            )
    assert len(all_runs) == 13 and sum(r["searches"] for r in all_runs) == 217
    dump(
        REPORT / "historical_coverage.json",
        {
            "runs": all_runs,
            "independent_questions": 10,
            "searches": 217,
            "returned_window_slots": 1085,
            "method": "Every executed query and all five hashed snippets; detailed human coding in relation observations; no concurrent batch feedback.",
        },
    )
    print("13 histories, 217 executed queries, 1085 verified windows")


def preview(case, numbers=None, arm="O", full=False):
    rows = read(FD / "review" / (case + "-" + arm + ".scan.json"))
    for e in rows:
        n = int(e["receipt"][-2:])
        if numbers and n not in numbers:
            continue
        print(e["receipt"], e["turn"], e["query"])
        if full:
            for w in e["windows"]:
                print(
                    w["rank"], w["title"][:100], w["excerpt"].replace("\n", " ")[:130]
                )
        else:
            print(" / ".join(w["title"][:48] for w in e["windows"]))


if __name__ == "__main__":
    scan()
