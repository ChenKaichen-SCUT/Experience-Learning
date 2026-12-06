"""Independent local candidate generation, admission, consolidation and asset custody."""

import json
import re
import sys
from contextlib import contextmanager
from alf0_model import ALIAS, SAMPLING, Technical, generate, hermetic, post
from alf2_common import (
    A,
    GUARDS,
    MIX,
    P,
    R,
    W,
    W0,
    W1,
    ROOT,
    actual,
    base_prompt,
    digest,
    events,
    exclusive,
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
from alf2_server import server

FIELDS = ("when", "do", "check", "except")
SPECIFIC = re.compile(r"\b(?:[BC]\d{2}(?:-r\d)?|d\d{3}|[a-z]+ \d+)\b", re.I)


def prompt(n):
    return (P / "prompts" / (n + ".txt")).read_text(encoding="utf8")


def ids(arm):
    return tuple(f"G{i:02}" for i in range(1, 9)) if arm == "G" else MIX


def learning(arm):
    assert arm in ("G", "L")
    return W / "learning" / arm


def contract():
    return {
        "role": "system",
        "content": "You write guidance for a separate actor. The actor's unchanged interface is quoted below.\n\n"
        + base_prompt(),
    }


def packet(c):
    path = W / "imports" / (c + ".json")
    assert filehash(path) == read(P / "source_selection.json")["packets"][c]
    return read(path)


def render(packs):
    parts = []
    for p in packs:
        parts.append(
            f"Attempt {p['run']} | official {p['status']} | reference {p['reference']} | {p['decisions']} decisions, {p['steps']} steps"
        )
        for e in p["timeline"]:
            if "actor" in e:
                parts.append(
                    e["id"] + "\nActor: " + e["actor"] + "\nReceived: " + e["feedback"]
                )
            else:
                parts.append(e["id"] + "\nReceived: " + e["observation"])
    return "\n".join(parts)


def messages(arm, c):
    common = prompt("brief") + "\n\n" + prompt("candidate")
    if arm == "L":
        common += "\n\n" + prompt("compare") + "\n\n" + render(packet(c))
    return [contract(), {"role": "user", "content": common}]


def unpack(raw):
    s = raw.strip()
    if s.startswith("\x60\x60\x60"):
        m = re.fullmatch(
            r"\x60\x60\x60(?:json)?\s*\n(.*?)\n\x60\x60\x60", s, re.S | re.I
        )
        if not m:
            raise ValueError("fenced JSON structure")
        s = m[1]
    v = json.loads(s)
    if not isinstance(v, dict):
        raise ValueError("expected object")
    return v


def count(wire):
    return post(
        "/v1/chat/completions/input_tokens",
        dict(model=ALIAS, messages=wire, **SAMPLING),
    )["input_tokens"]


def ntokens(text):
    return (
        len(post("/tokenize", {"content": text, "add_special": False})["tokens"])
        if text
        else 0
    )


@contextmanager
def serving(label):
    model = read(P / "model.lock.json")
    with server(label, model["layers"], model["context"]) as info:
        assert (
            info["args"][3:] == model["argv"]
            and info["defaults"] == model["defaults"]
            and info["offloaded"] == 37
        )
        yield


def request(arm, label, wire, ns):
    folder = learning(arm) / "http"
    seed = actual(ns)
    rsp, meta = generate(folder, label, wire, seed["actual"], 16384)
    return rsp["choices"][0]["message"]["content"], meta


def evidence(arm, c, data):
    problems = []
    if data.get("status") != "ok":
        return ["model_" + str(data.get("status"))]
    if not all(
        isinstance(data.get(k), str) and data[k].strip() for k in (*FIELDS, "falsifier")
    ):
        problems.append("missing_text")
    if (
        not isinstance(data.get("alternative_explanations"), list)
        or not isinstance(data.get("before_visible_event_ids"), list)
        or not isinstance(data.get("evidence"), list)
    ):
        return problems + ["schema"]
    if any(SPECIFIC.search(str(data.get(k, ""))) for k in FIELDS):
        problems.append("case_specific")
    if arm == "G":
        if (
            data["evidence"]
            or data["before_visible_event_ids"]
            or data.get("support") != "generic_hypothesis"
        ):
            problems.append("generic_claims_evidence")
        return problems
    timelines = {e["id"]: (e, r["status"]) for r in packet(c) for e in r["timeline"]}
    if not data["before_visible_event_ids"] or any(
        k not in timelines for k in data["before_visible_event_ids"]
    ):
        problems.append("missing_or_invalid_before_id")
    if data.get("support") not in ("observed_only", "matched_opportunity"):
        problems.append("unsupported_grade")
    sides = set()
    for q in data["evidence"]:
        if not isinstance(q, dict):
            problems.append("evidence_schema")
            continue
        pair = timelines.get(q.get("event_id"))
        if not pair:
            problems.append("event_id")
            continue
        e, outcome = pair
        side = "success" if outcome == "won" else "failure"
        excerpt = q.get("exact_excerpt")
        if (
            q.get("side") != side
            or not isinstance(excerpt, str)
            or not excerpt.strip()
            or not any(
                excerpt in e.get(k, "") for k in ("actor", "feedback", "observation")
            )
        ):
            problems.append("inexact_quote_or_side")
        else:
            sides.add(side)
    if sides != {"success", "failure"}:
        problems.append("both_sides_not_verified")
    return sorted(set(problems))


def candidates(arm):
    verify_files(P / "freeze.json")
    assert not (W / "episodes").exists()
    for i, c in enumerate(ids(arm), 1):
        out = learning(arm) / (c + ".json")
        if out.exists():
            continue
        wire = messages(arm, c)
        ns = f"generic|candidate|{i:02}" if arm == "G" else "history|candidate|" + c
        with serving("learn-" + c):
            length = count(wire)
            if length + 1 >= 16384:
                save(
                    out,
                    dict(
                        id=c,
                        arm=arm,
                        ns=ns,
                        count=length,
                        data={},
                        issues=["physical_context_unknown"],
                        wire_sha256=digest(wire),
                    ),
                )
                continue
            raw, m = request(arm, c, wire, ns)
        try:
            data = unpack(raw)
            issues = evidence(arm, c, data)
        except (ValueError, TypeError):
            data = {}
            issues = ["malformed_candidate"]
        save(
            out,
            dict(
                id=c,
                arm=arm,
                ns=ns,
                count=length,
                data=data,
                issues=issues,
                wire_sha256=digest(wire),
                meta_sha256=digest(m),
            ),
        )
        print(c, issues or "requires semantic admission", flush=True)


def guard_packets(short=False):
    result = []
    ranges = {}
    for c in GUARDS:
        p = packet(c)[0]
        ev = p["timeline"]
        keep = set(range(len(ev)))
        if short:
            keep = {0}
            visited = set()
            for i, e in enumerate(ev[1:], 1):
                move = (
                    e["actor"].startswith("ACTION: go to ")
                    and not e["feedback"].strip() == "Nothing happens."
                )
                if e["feedback"].strip() == "Nothing happens." or (
                    move and e["actor"] in visited
                ):
                    keep.update(range(max(0, i - 1), min(len(ev), i + 3)))
                if move:
                    visited.add(e["actor"])
        ranges[c] = [e["id"] for i, e in enumerate(ev) if i not in keep]
        result.append(dict(p, timeline=[e for i, e in enumerate(ev) if i in keep]))
    return result, ranges


def merged(data, allowed):
    rules = data.get("rules")
    if not isinstance(rules, list) or len(rules) > 6:
        raise ValueError("rules list, maximum six")
    body = []
    for rule in rules:
        if not isinstance(rule, dict) or not all(
            isinstance(rule.get(k), str) and rule[k].strip() and "\n" not in rule[k]
            for k in FIELDS
        ):
            raise ValueError("four nonempty single-line fields")
        if (
            not isinstance(rule.get("source_ids"), list)
            or not rule["source_ids"]
            or not set(rule["source_ids"]) <= allowed
        ):
            raise ValueError("invalid provenance")
        text = "; ".join(k.title() + ": " + rule[k].strip() for k in FIELDS)
        if SPECIFIC.search(text):
            raise ValueError("case-specific rule")
        body.append(text)
    return "\n\n".join(body)


def merge(arm):
    verify_files(P / "freeze.json")
    assert not (W / "episodes").exists()
    review = read(R / ("admission_" + arm + ".json"))
    assert list(review) == list(ids(arm))
    eligible = {}
    for c, decision in review.items():
        rec = read(learning(arm) / (c + ".json"))
        if decision["admit"]:
            assert not rec["issues"]
            eligible[c] = rec["data"]
    if (learning(arm) / "consolidated.json").exists():
        return
    heading = prompt("merge") + "\n\n" + json.dumps(eligible, ensure_ascii=False)
    chunks = [contract(), {"role": "user", "content": heading}]
    omitted = {}
    with serving("merge-" + arm):
        if arm == "L":
            guards, omitted = guard_packets()
            chunks[-1]["content"] = heading + "\n\nGuard attempts:\n" + render(guards)
            if count(chunks) + 1 >= 16384:
                guards, omitted = guard_packets(True)
                chunks[-1]["content"] = (
                    heading + "\n\nGuard event windows:\n" + render(guards)
                )
        assert count(chunks) + 1 < 16384, "guard material does not fit"
        raw, m = request(arm, "merge", chunks, "merge|" + arm)
        try:
            data = unpack(raw)
            body = merged(data, set(eligible))
        except (TypeError, ValueError) as exc:
            if str(exc) in ("invalid provenance", "case-specific rule"):
                raise
            wire = [
                contract(),
                {
                    "role": "user",
                    "content": prompt("repair")
                    + "\n"
                    + prompt("merge")
                    + "\nOriginal output:\n"
                    + raw
                    + "\nSchema error: "
                    + str(exc),
                },
            ]
            raw, m = request(arm, "repair", wire, "repair|" + arm)
            data = unpack(raw)
            body = merged(data, set(eligible))
        size = ntokens(body)
        assert size <= 600, "consolidation exceeds the frozen body limit"
    save(
        learning(arm) / "consolidated.json",
        dict(
            data=data,
            body=body,
            tokens=size,
            guard_omissions=omitted,
            source_ids=list(eligible),
            meta_sha256=digest(m),
        ),
    )


def freeze_assets():
    verify_files(P / "freeze.json")
    if (P / "asset_freeze.json").exists():
        verify_files(P / "asset_freeze.json")
        return
    from alf0_actor import initial, advance

    assert not (W / "episodes").exists() and not (W / "custodian").exists()
    entries = []
    receipts = []
    assets = {}
    for arm in ("G", "L"):
        folder = learning(arm)
        merged_record = read(folder / "consolidated.json")
        reviews = read(R / ("admission_" + arm + ".json"))
        check = read(R / ("consolidation_audit_" + arm + ".json"))
        assert check["accepted"] and check["body_sha256"] == sha(
            merged_record["body"].encode()
        )
        for c in ids(arm):
            rec = read(folder / (c + ".json"))
            data = rec["data"]
            entries.append(
                dict(
                    id=c,
                    arm=arm,
                    case=c if arm == "L" else None,
                    status=data.get("status"),
                    issues=rec["issues"],
                    **reviews[c],
                    proposal_sha256=digest(data),
                    evidence=[
                        dict(
                            event_id=q.get("event_id"),
                            side=q.get("side"),
                            quote_sha256=digest(q.get("exact_excerpt")),
                        )
                        for q in data.get("evidence", [])
                        if isinstance(q, dict)
                    ],
                    before_ids=data.get("before_visible_event_ids", []),
                    wire_sha256=rec["wire_sha256"],
                    input_tokens=rec["count"],
                )
            )
        for mpath in sorted((folder / "http").glob("*.meta.json")):
            m = read(mpath)
            req = read(mpath.with_name(m["id"] + ".request.json"))
            receipts.append(dict(arm=arm, **m, history_sha256=digest(req["messages"])))
        body = merged_record["body"]
        write_text(A / (arm + ".md"), body)
        rules = merged_record["data"]["rules"]
        prov = dict(
            arm=arm,
            rules=rules,
            admission=reviews,
            guard_event_omissions=merged_record["guard_omissions"],
            audit=check,
            source_event_mapping={
                r["id"]: r["evidence"]
                for r in entries
                if r["arm"] == arm and r["admit"]
            },
            omitted=merged_record["data"].get("omitted", []),
        )
        save(A / (arm + ".provenance.json"), prov)
        assets[arm] = dict(
            chars=len(body),
            tokens=merged_record["tokens"],
            rules=len(rules),
            body_sha256=sha(body.encode()),
        )
    jsonl(R / "learning_receipts.redacted.jsonl", receipts)
    jsonl(R / "learning_admission.jsonl", entries)
    sizes = sorted(
        (read(path)["counted"], str(path))
        for path in (W1 / "episodes").glob("B*-r*/http/d*.meta.json")
        if re.fullmatch(r"B\d{2}-r[123]", path.parents[1].name)
    )
    from pathlib import Path

    source = Path(sizes[-1][1])
    req = read(source.with_name(source.name.replace(".meta.", ".request.")))["messages"]
    smoke = read(W0 / "smoke/environment.json")
    syn = initial(smoke["route"][0])
    for i, state in enumerate(smoke["negative"][1:], 1):
        cmd = "go to nonexistent receptacle 9999" if i == 1 else "look"
        syn = advance(syn, "ACTION: " + cmd, "action", state)
    lengths = {}
    with serving("asset-capacity"):
        for arm in ("O", "G", "L"):
            lengths[arm] = {}
            for label, wire in (("synthetic_50", syn), ("longest_source", req)):
                current = [dict(wire[0], content=system(arm)), *wire[1:]]
                lengths[arm][label] = count(current)
                assert lengths[arm][label] + 512 < 16384
    local_read = [
        *A.glob("*"),
        R / "learning_receipts.redacted.jsonl",
        R / "learning_admission.jsonl",
        *R.glob("admission_*.json"),
        *R.glob("consolidation_audit_*.json"),
        P / "freeze.json",
    ]
    save(
        P / "asset_freeze.json",
        dict(
            utc=now(),
            files={p.relative_to(ROOT).as_posix(): filehash(p) for p in local_read},
            assets=assets,
            capacity=lengths,
            longest_source=source.parents[1].name + ":" + source.name.split(".")[0],
            systems={a: sha(system(a).encode()) for a in ("O", "G", "L")},
            no_new_game_resets=True,
        ),
    )


if __name__ == "__main__":
    hermetic()
    with exclusive():
        if sys.argv[1] == "freeze":
            freeze_assets()
        else:
            {"candidates": candidates, "merge": merge}[sys.argv[1]](sys.argv[2])
