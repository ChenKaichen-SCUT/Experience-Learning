"""One proposal per slot. The program binds facts, and assembles only unchanged accepted fields."""

import re
from collections import defaultdict
from alf1_common import seal
from alf2r_common import (
    A,
    GUARDS,
    MIX,
    P,
    R,
    ROOT,
    SHELL,
    W,
    W0,
    W1,
    W2,
    base_prompt,
    digest,
    filehash,
    jsonl,
    lines,
    now,
    read,
    save,
    sha,
    system,
    verify_files,
    write_text,
)
from alf2r_local import count, draw, prompt, serving, tokens
from alf2r_material import T_WINDOWS, all_events, load_pack, render, t_pair

FIELDS = ("WHEN", "DO", "CHECK", "EXCEPT")


def ids(arm):
    return tuple(f"G{i:02}" for i in range(1, 9)) if arm == "G" else MIX


def source_view(c, rep, compact):
    pack = load_pack(c)
    sel = set(read(W / "materials/learning_focus.json")[c]) if rep == "C" else None
    return render(pack, sel, compact), set(all_events(pack)) if sel is None else sel


def wire(arm, c, rep="B", compact=False):
    w = [
        {
            "role": "system",
            "content": "Prepare guidance for a separate actor. Its original interface is quoted below.\n\n"
            + base_prompt(),
        },
        {
            "role": "user",
            "content": prompt("brief")
            + "\n\n"
            + prompt("generic" if arm == "G" else "historical"),
        },
    ]
    if arm == "L":
        w[1]["content"] += "\n\nPAST RECORDS\n" + source_view(c, rep, compact)[0]
    return w


def parse(raw, arm):
    s = raw.strip()
    fenced = re.fullmatch(
        r"\x60\x60\x60(?:text|plaintext)?[ \t]*\r?\n(.*?)\r?\n\x60\x60\x60",
        s,
        re.S | re.I,
    )
    if fenced:
        s = fenced[1].strip()
    if s == "NONE":
        return dict(status="none", fields={}, events=[], errors=[])
    rows = s.splitlines()
    fields = {}
    errors = []
    expected = (("EVENTS",) + FIELDS) if arm == "L" else FIELDS
    names = []
    for row in rows:
        m = re.fullmatch(r"([A-Za-z]+):[ \t]*(\S.*)", row.strip())
        if not m:
            errors.append("parse_invalid")
            continue
        k = m[1].upper()
        names.append(k)
        if k in fields or k not in expected:
            errors.append("parse_invalid")
        else:
            fields[k] = m[2].strip()
    if tuple(names) != expected:
        errors.append("parse_invalid")
    selected = fields.pop("EVENTS", "").split()
    if arm == "L" and (
        not 2 <= len(selected) <= 4
        or len(set(selected)) != len(selected)
        or any(not re.fullmatch(r"E\d{3}", s) for s in selected)
    ):
        errors.append("id_invalid")
    return dict(
        status="proposal", fields=fields, events=selected, errors=sorted(set(errors))
    )


def bindings(arm, c, candidate, visible):
    if arm == "G":
        return [], list(candidate["errors"])
    pack = all_events(load_pack(c))
    bound = []
    errors = list(candidate["errors"])
    for eid in candidate["events"]:
        if eid not in visible or eid not in pack:
            errors.append("id_invalid")
            continue
        e = pack[eid]
        bound.append(
            dict(
                event=eid,
                run=e["run"],
                d=e["decision"],
                env_step=e["step"],
                outcome=e["outcome"],
                prefix=e["prefix_sha256"],
                event_file=e["event_file_sha256"],
                ordinary={k: sha(e[k].encode()) for k in ("before", "action", "after")},
            )
        )
    if candidate["status"] != "none" and {x["outcome"] == "won" for x in bound} != {
        False,
        True,
    }:
        errors.append("wrong_side")
    return bound, sorted(set(errors))


def generate_arm(arm):
    verify_files(P / "freeze.json")
    assert (P / "representation_decision.json").is_file() and not (
        W / "custodian"
    ).exists()
    if arm == "L":
        assert (P / "G_candidates.seal.json").is_file()
    rep = read(P / "representation_decision.json")["representation"]
    plans = read(P / "wire_plan.json")["proposals"]
    outputs = {}
    for c in ids(arm):
        spec = plans[c]["G" if arm == "G" else rep]
        real = spec["representation"]
        w = wire(arm, c, real, spec["compact"])
        assert digest(w) == spec["wire"]
        rec = draw("proposals", c, "proposal|" + c, w)
        cand = parse(rec.get("ordinary", ""), arm)
        visible = source_view(c, real, spec["compact"])[1] if arm == "L" else set()
        bound, errors = bindings(arm, c, cand, visible)
        if rec["status"] != "confirmed":
            errors.append("technical_unknown")
        path = W / "proposals" / c / "candidate.json"
        save(
            path,
            dict(
                c=c,
                arm=arm,
                parsed=cand,
                bound=bound,
                errors=errors,
                wire=digest(w),
                response_text_sha=digest(rec.get("ordinary")),
                presentation=real,
            ),
        )
        outputs[c] = path
        print(c, cand["status"], errors, flush=True)
    seal(P / (arm + "_candidates.seal.json"), outputs)


def body(fields):
    return "\n".join(k.title() + ": " + fields[k] for k in FIELDS)


def choose(candidates, limit=tokens):
    used = {}
    rules = []
    dropped = {}
    texts = []
    for c, fields in candidates:
        normalized = tuple(" ".join(fields[k].split()) for k in FIELDS)
        if normalized in used:
            dropped[c] = "exact duplicate of " + used[normalized]
            continue
        used[normalized] = c
        if len(rules) >= 6:
            dropped[c] = "six-rule maximum"
            continue
        s = body(fields)
        if limit("\n\n".join([*texts, s])) > 600:
            dropped[c] = "capacity"
            continue
        rules.append(c)
        texts.append(s)
    return rules, dropped


def historical_body():
    boundary = prompt("T-boundary")
    texts = []
    refs = []
    dropped = []
    short = False
    for c, ranges in T_WINDOWS:
        text, b = t_pair(c, ranges)
        if tokens("\n\n".join([boundary, *texts, text])) <= 600:
            texts.append(text)
            refs += b
            continue
        if texts:
            dropped.append(c)
            continue
        assert c == "B08"
        short = True

        # Keep both d007 events, then greedily add the specified success events in order.
        def small(extra):
            p = load_pack("B08")
            out = []
            bound = []
            for rn, ds in [(1, [7, *extra]), (3, [7])]:
                run = next(x for x in p if int(x["run"][-1]) == rn)
                es = run["events"]
                out.append(
                    f"Past attempt {run['run']}, eventual outcome {run['outcome']}. Partial excerpt: steps {', '.join(map(str, ds))} of {len(es)}; other steps omitted."
                )
                prev = 0
                for d in ds:
                    e = es[d - 1]
                    if d != prev + 1:
                        out.append("Before: " + e["before"])
                    out.extend([f"{d} {e['action']}", e["after"]])
                    prev = d
                    bound.append(
                        dict(
                            run=e["run"],
                            d=d,
                            file=e["event_file_sha256"],
                            before=sha(e["before"].encode()),
                            action=sha(e["action"].encode()),
                            after=sha(e["after"].encode()),
                        )
                    )
            return "\n".join(out), bound

        text, b = small([])
        size = tokens(boundary + "\n\n" + text)
        assert size <= 1200, "no reliable example fits physical study capacity"
        cap = 600 if size <= 600 else 1200
        extra = []
        for d in (8, 10):
            trial, br = small([*extra, d])
            if tokens(boundary + "\n\n" + trial) <= cap:
                extra.append(d)
                text, b = trial, br
        texts.append(text)
        refs += b
    result = "\n\n".join([boundary, *texts])
    return result, dict(
        refs=refs,
        short_first_pair=short,
        omitted_pairs=dropped,
        max_capacity=1200 if tokens(result) > 600 else 600,
    )


def freeze_assets():
    verify_files(P / "freeze.json")
    if (P / "asset_freeze.json").exists():
        verify_files(P / "asset_freeze.json")
        return
    assert not (W / "custodian").exists()
    rev = read(R / "semantic_review.json")
    candidates = {}
    entries = []
    kept = {}
    omitted = {}
    assets = {}
    public_files = []
    with serving("asset-tokenizer"):
        for arm in ("G", "L"):
            assert (P / (arm + "_candidates.seal.json")).is_file()
            proposals = []
            candidates[arm] = {}
            for c in ids(arm):
                path = W / "proposals" / c / "candidate.json"
                d = read(path)
                assert (
                    filehash(path)
                    == read(P / (arm + "_candidates.seal.json"))["files"][c]
                )
                opinion = rev[c]
                approved = opinion["admit"]
                fields = d["parsed"]["fields"]
                if approved:
                    assert not d["errors"] and d["parsed"]["status"] == "proposal"
                    proposals.append((c, fields))
                    candidates[arm][c] = fields
                entries.append(
                    dict(
                        id=c,
                        arm=arm,
                        parsed=d["parsed"]["status"],
                        format_valid="parse_invalid" not in d["errors"],
                        errors=d["errors"],
                        bound=d["bound"],
                        evidence_selection_valid=(
                            not {"id_invalid", "wrong_side"}.intersection(d["errors"])
                            and bool(d["bound"])
                        )
                        if arm == "L"
                        else None,
                        fields=fields if approved else None,
                        field_hashes={k: sha(v.encode()) for k, v in fields.items()},
                        response_sha=d["response_text_sha"],
                        real_receipt=filehash(
                            W / "proposals" / c / "http/call.response.json"
                        ),
                        input_wire=d["wire"],
                        review=opinion,
                    )
                )
            kept[arm], omitted[arm] = choose(proposals)
        if kept["G"] and kept["L"]:
            k = min(len(kept["G"]), len(kept["L"]))
            for arm in ("G", "L"):
                for c in kept[arm][k:]:
                    omitted[arm][c] = "equal rule count"
                kept[arm] = kept[arm][:k]
        history = "L" if kept["L"] else "T"
        active = ["O"] + (["G"] if kept["G"] else []) + [history]
        for arm in active[1:]:
            if arm == "T":
                text, detail = historical_body()
                dest = W / "assets/T.md"
            else:
                text = "\n\n".join(body(candidates[arm][c]) for c in kept[arm])
                detail = dict(kept=kept[arm])
                dest = A / (arm + ".md")
                public_files.append(dest)
            write_text(dest, text)
            assets[arm] = dict(
                sha256=filehash(dest),
                characters=len(text),
                tokens=tokens(text),
                **detail,
            )
        source = read(W0 / "smoke/environment.json")
        from alf0_actor import advance, initial

        syn = initial(source["route"][0])
        for i, ob in enumerate(source["negative"][1:], 1):
            cmd = "go to nonexistent receptacle 9999" if i == 1 else "look"
            syn = advance(syn, "ACTION: " + cmd, "action", ob)
        frozen_old = read(ROOT / "protocol/alf2/source_import.lock.json")
        longest = max(
            (read(p)["counted"], str(p))
            for p in (W1 / "episodes").glob("B*-r[123]/http/*.meta.json")
        )
        from pathlib import Path

        path = Path(longest[1])
        real = read(path.with_name(path.name.replace(".meta.", ".request.")))[
            "messages"
        ]
        capacities = {
            a: {
                k: count([dict(ws[0], content=system(a)), *ws[1:]])
                for k, ws in (("synthetic_50", syn), ("longest_natural", real))
            }
            for a in active
        }
        assert all(v + 512 < 16384 for d in capacities.values() for v in d.values())
    jsonl(R / "candidate_audit.jsonl", entries)
    save(
        A / "provenance.json",
        dict(
            route=history,
            kept=kept,
            omitted=omitted,
            assets=assets,
            review=filehash(R / "semantic_review.json"),
            no_model_consolidation=True,
            candidates={
                r["id"]: dict(
                    original_response=r["real_receipt"],
                    bound=r["bound"],
                    admitted=r["review"]["admit"],
                )
                for r in entries
            },
        ),
    )
    save(
        R / "asset_comparison.json",
        dict(
            active_arms=active,
            selected_route=history,
            assets=assets,
            kept=kept,
            omitted=omitted,
            receipt_candidates=16,
            G_to_history_token_ratio=(assets["G"]["tokens"] / assets[history]["tokens"])
            if "G" in active
            else None,
            guard_runs=[load_pack(c)[0]["run"] for c in GUARDS],
        ),
    )
    original = read(P / "inherited_sample.lock.json")["queue"]
    q = []
    for s in original:
        if s["arm"] == "G" and "G" not in active:
            continue
        a = history if s["arm"] == "L" else s["arm"]
        q.append(dict(s, arm=a, run=s["case"] + "-" + a, original_slot=s["run"]))
    pf = [
        P / "freeze.json",
        P / "representation_decision.json",
        P / "G_candidates.seal.json",
        P / "L_candidates.seal.json",
        R / "semantic_review.json",
        R / "candidate_audit.jsonl",
        R / "asset_comparison.json",
        A / "provenance.json",
        *public_files,
    ]
    save(
        P / "asset_freeze.json",
        dict(
            utc=now(),
            route=history,
            arms=active,
            queue=q,
            assets=assets,
            systems={a: sha(system(a).encode()) for a in active},
            capacity=capacities,
            files={p.relative_to(ROOT).as_posix(): filehash(p) for p in pf},
            new_game_resets=0,
            expected_active=len(q),
        ),
    )
