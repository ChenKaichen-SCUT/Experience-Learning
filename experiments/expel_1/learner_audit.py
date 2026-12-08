"""Post-learning measurements. Nothing in this module enters prompts or rule updates."""

import re
from collections import Counter
from study import BASE_OUT, OUT, jsonl, lines, save, packed
from learning1 import inspect_proposals
import upstream as off


def applied_operations(row):
    """Join the upstream updater's actual recorded writes to its original operation order."""
    past = row["rules_before"]
    rejects = Counter(
        tuple(z["operation"])
        for z in row["rejected_operations"]
        if z["stage"] == "updater"
    )
    executed = []
    decisions = []
    for position, (label, text) in enumerate(row["parsed_operations"], 1):
        op = label.split()[0]
        n = int(label.split()[1]) if len(label.split()) > 1 else None
        item = dict(
            position=position,
            submitted=label,
            text=text,
            number=n,
            kind=op,
            existing_target_in_display=(1 <= n <= len(past))
            if op != "ADD" and n is not None
            else None,
        )
        if rejects[(label, text)]:
            rejects[(label, text)] -= 1
            item["applied_as"] = None
        else:
            kind = (
                "AGREE"
                if op == "EDIT" and off.rules.is_existing_rule(past, text)
                else op
            )
            item["applied_as"] = kind
            executed.append(item)
        decisions.append(item)
    assert not any(rejects.values())
    order = ("REMOVE", "AGREE", "EDIT", "ADD")
    executed.sort(key=lambda item: order.index(item["applied_as"]))
    recorded = [e for e in row["changes"] if e["after"] is not None]
    if row["update_exception"]:
        assert not recorded
        for item in executed:
            item.update(applied_as=None, exception=row["update_exception"])
        return decisions
    for item, event in zip(executed, recorded, strict=True):
        item["actual_table_index"] = event["index"]
        item["before"], item["after"] = event["before"], event["after"]
        if item["kind"] != "ADD":
            item["matches_written_index"] = item["number"] == event["index"]
    return decisions


def lineages(rows):
    table = []
    histories = {}
    counter = 0
    for row in rows:
        assert [x[1:] for x in table] == row["rules_before"]
        for e in row["changes"]:
            j = e["index"] - 1
            if e["before"] is None:
                assert j == len(table)
                counter += 1
                key = f"lineage-{counter:03}"
                table.append([key, *e["after"]])
                histories[key] = []
            else:
                key = table[j][0]
                assert table[j][1:] == e["before"]
                table[j] = [key, *e["after"]] if e["after"] is not None else [key]
            histories[key].append(
                dict(call_id=row["call_id"], trajectory_ids=row["trajectory_ids"], **e)
            )
        table = sorted(
            (t for t in table if len(t) == 3 and t[2] > 0), key=lambda t: -t[2]
        )
        assert [x[1:] for x in table] == row["rules_after"]
    return dict(
        final=[
            dict(number=i, lineage=k, text=t, votes=n, history=histories[k])
            for i, (k, t, n) in enumerate(table, 1)
        ],
        deleted={k: v for k, v in histories.items() if k not in {r[0] for r in table}},
    )


def stage_metrics(rows, annotated):
    ids = {r["call_id"] for r in rows}
    anns = [x for x in annotated if x["call_id"] in ids]
    suggested = [l for x in anns for l in x["lines"] if l["proposal"]]
    parsed = [op for x in anns for op in x["operations"]]
    changed = [r for r in rows if r["rules_before"] != r["rules_after"]]
    return dict(
        calls=len(rows),
        input_tokens=sum(r["usage"]["prompt_tokens"] for r in rows),
        output_tokens=sum(r["usage"]["completion_tokens"] for r in rows),
        seconds=sum(r["seconds"] for r in rows),
        proposed_lines=len(suggested),
        unparsed_proposals=sum(not l["parsed"] for l in suggested),
        nonproposal_unparsed_lines=sum(
            not l["proposal"] and not l["parsed"] for x in anns for l in x["lines"]
        ),
        parsed_operations=len(parsed),
        parsed_by_kind=Counter(op["kind"] for op in parsed),
        parsed_calls=sum(bool(r["parsed_operations"]) for r in rows),
        zero_parsed_calls=[r["call_id"] for r in rows if not r["parsed_operations"]],
        updater_rejections=sum(
            z["stage"] == "updater" for r in rows for z in r["rejected_operations"]
        ),
        actual_operations=sum(op["applied_as"] is not None for op in parsed),
        actual_by_kind=Counter(op["applied_as"] for op in parsed if op["applied_as"]),
        accepted_edits_reinterpreted_as_agree=sum(
            op["kind"] == "EDIT" and op["applied_as"] == "AGREE" for op in parsed
        ),
        accepted_targeted_writes_with_different_index=sum(
            op.get("matches_written_index") is False for op in parsed
        ),
        changed_calls=[r["call_id"] for r in changed],
        changed_mixed_games=sorted(
            {r["game_alias"] for r in changed if r["stage"] == "compare"}
        ),
        contributing_trajectory_ids=sorted(
            {t for r in changed for t in r["trajectory_ids"]}
        ),
        exceptions=[r["call_id"] for r in rows if r["update_exception"]],
    )


def audit_learning():
    from protocol1 import format_blocks

    group_rows = {
        "P0": lines(BASE_OUT / "learning_trace.jsonl"),
        "P1": lines(OUT / "learning_trace_p1.jsonl"),
    }
    allstats = {}
    evidence = []
    for version, rows in group_rows.items():
        final = rows[-1]["rules_after"]
        annotation = [
            dict(
                call_id=r["call_id"],
                lines=inspect_proposals(
                    r["raw_model_output"], r["rules_before"], final
                ),
                operations=applied_operations(r),
            )
            for r in rows
        ]
        evidence.extend(dict(learner=version, **x) for x in annotation)
        stats = {
            key: stage_metrics(
                [r for r in rows if key == "all" or r["stage"] == key], annotation
            )
            for key in ("all", "compare", "success")
        }
        ancestry = lineages(rows)
        calls = {r["call_id"]: r for r in rows}
        comparison_sources = []
        for rule in ancestry["final"]:
            last_wording = next(
                e
                for e in reversed(rule["history"])
                if e["before"] is None or e["before"][0] != e["after"][0]
            )
            assert last_wording["after"][0] == rule["text"]
            source = calls[last_wording["call_id"]]
            rule["retained_wording_source"] = {
                k: source.get(k)
                for k in ("call_id", "stage", "game_alias", "trajectory_ids")
            }
            if source["stage"] == "compare":
                comparison_sources.append(source)
        stats["final"] = dict(
            count=len(final),
            contains_placeholders=sum(
                bool(re.search(r"<[^>]*RULE[^>]*>", t, re.I)) for t, n in final
            ),
            all_uppercase_bodies=sum(t.isupper() for t, n in final),
            exact_wording_overlap_other_learner=len(
                {t for t, n in final}
                & {
                    t
                    for t, n in group_rows["P1" if version == "P0" else "P0"][-1][
                        "rules_after"
                    ]
                }
            ),
            retained_wordings_from_comparisons=len(comparison_sources),
            mixed_games_with_retained_wording=sorted(
                {r["game_alias"] for r in comparison_sources}
            ),
            trajectories_in_retained_wording_comparisons=sorted(
                {t for r in comparison_sources for t in r["trajectory_ids"]}
            ),
            history=ancestry,
        )
        allstats[version] = stats
    p0lines = [
        l
        for entry in evidence
        if entry["learner"] == "P0"
        for l in entry["lines"]
        if l.get("integer_form") == "embedded_label" and not l["parsed"]
    ]
    adds = [l for l in p0lines if l["op"] == "ADD"]
    refs = [l for l in p0lines if l["op"] != "ADD"]
    stripped_add_acceptance = []
    old = {r["call_id"]: r for r in group_rows["P0"]}
    for x in evidence:
        if x["learner"] != "P0":
            continue
        for l in x["lines"]:
            if l.get("op") != "ADD" or l.get("integer_form") != "embedded_label":
                continue
            only = "ADD: " + l["proposed_body"]
            parser = off.rules.parse_rules(only)
            prior = old[x["call_id"]]["rules_before"]
            applied = off.rules.update_rules(
                [tuple(z) for z in prior], list(parser), list_full=len(prior) >= 15
            )
            stripped_add_acceptance.append(
                dict(
                    call_id=x["call_id"],
                    line=l["line"],
                    parses=bool(parser),
                    would_change_this_single_archived_state=packed(applied)
                    != packed(prior),
                )
            )
    allstats["p0_malformed"] = dict(
        lines=len(p0lines),
        add_lines=len(adds),
        targeted_lines=len(refs),
        flags=Counter(f for l in p0lines for f in l["flags"]),
        unexpected_number_targets=sum(
            l["displayed_slot"] not in l["slots_with_embedded_label"] for l in refs
        ),
        exact_body_absent_from_final=sum(
            not l["wording_in_final_ignoring_leading_label"] for l in p0lines
        ),
        distinct_absent_wordings=len(
            {
                l["proposed_body"]
                for l in p0lines
                if not l["wording_in_final_ignoring_leading_label"]
            }
        ),
        add_only_single_line_check=stripped_add_acceptance,
    )
    old_format, new_format = format_blocks()
    allstats["prompt_components"] = dict(
        p0=old_format, p1=new_format, upstream_suffix=off.human.CRITIQUE_SUMMARY_SUFFIX
    )
    jsonl(OUT / "operation_audit.jsonl", evidence)
    save(OUT / "learning_metrics.json", allstats)
    return allstats
