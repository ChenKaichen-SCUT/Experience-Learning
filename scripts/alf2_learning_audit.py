"""Reread confirmed learning transports offline, including rejected proposals and failed consolidation."""

import json
import re
import time
from unittest.mock import patch
from alf0_model import SAMPLING, generate
from alf2_common import (
    P,
    R,
    W,
    W1,
    actual,
    digest,
    filehash,
    jsonl,
    now,
    read,
    save,
    sha,
)
from alf2_learn import (
    evidence,
    contract,
    guard_packets,
    ids,
    learning,
    messages,
    merged,
    packet,
    prompt,
    render,
    unpack,
)


def safe_id(v):
    if isinstance(v, str) and re.fullmatch(r"B\d{2}-r[123]:(?:d\d{3}|reset)", v):
        return v
    return None


def source_event(v):
    token = safe_id(v)
    if not token:
        return None
    run, step = token.split(":")
    p = (
        W1
        / "episodes"
        / run
        / (("reset" if step == "reset" else step + ".event") + ".json")
    )
    return filehash(p) if p.is_file() else None


def material(arm):
    audit = read(R / ("admission_" + arm + ".json"))
    eligible = {
        c: read(learning(arm) / (c + ".json"))["data"]
        for c in ids(arm)
        if audit[c]["admit"]
    }
    heading = prompt("merge") + "\n\n" + json.dumps(eligible, ensure_ascii=False)
    if arm == "G":
        return [[contract(), {"role": "user", "content": heading}]], eligible
    variants = []
    for short in (False, True):
        guards, _ = guard_packets(short)
        variants.append(
            [
                contract(),
                {
                    "role": "user",
                    "content": heading
                    + (
                        "\n\nGuard event windows:\n"
                        if short
                        else "\n\nGuard attempts:\n"
                    )
                    + render(guards),
                },
            ]
        )
    return variants, eligible


def inspect_candidate(arm, c):
    rec = read(learning(arm) / (c + ".json"))
    src = rec["data"]
    review = read(R / ("admission_" + arm + ".json"))[c]
    checked = []
    real = {
        e["id"]: (e, p["status"])
        for p in (packet(c) if arm == "L" else [])
        for e in p["timeline"]
    }
    for item in src.get("evidence", []):
        if not isinstance(item, dict):
            continue
        eid = item.get("event_id")
        excerpt = item.get("exact_excerpt")
        side = item.get("side")
        info = real.get(eid)
        exact = bool(
            info
            and isinstance(excerpt, str)
            and excerpt.strip()
            and any(
                excerpt in info[0].get(k, "")
                for k in ("actor", "feedback", "observation")
            )
        )
        checked.append(
            dict(
                event=safe_id(eid),
                supplied_id_sha256=digest(eid),
                source_event_file_sha256=source_event(eid),
                claimed_side=side if side in ("success", "failure") else None,
                side_matches=bool(
                    info and side == ("success" if info[1] == "won" else "failure")
                ),
                excerpt_utf8_sha256=sha(excerpt.encode())
                if isinstance(excerpt, str)
                else None,
                exact_match=exact,
            )
        )
    return dict(
        id=c,
        arm=arm,
        proposal_sha256=digest(src),
        status=src.get("status"),
        claimed_support=src.get("support"),
        input_tokens=rec["count"],
        wire_sha256=rec["wire_sha256"],
        issues=rec["issues"],
        evidence=checked,
        **review,
        before_visible=[
            {"id": safe_id(v), "hash": digest(v), "source_file": source_event(v)}
            for v in src.get("before_visible_event_ids", [])
        ],
        reference_success=read(P / "source_selection.json")["cases"][c]["reference"]
        if arm == "L"
        else None,
    )


def run():
    started = now()
    t = time.perf_counter()
    receipts = []
    entries = []
    out = {}
    assert not (W / "custodian").exists() or (P / "asset_freeze.json").is_file()
    with patch(
        "alf0_model.server_request", side_effect=AssertionError("no transport in audit")
    ):
        for arm in ("G", "L"):
            folder = learning(arm) / "http"
            variants, eligible = material(arm)
            origin_raw = None
            struct_error = None
            ids_here = [*ids(arm), "merge"] + (
                ["repair"] if (folder / "repair.dispatch.json").is_file() else []
            )
            assert {
                p.name.split(".")[0] for p in folder.glob("*.dispatch.json")
            } == set(ids_here)
            merge_status = []
            for j, key in enumerate(ids_here, 1):
                req = read(folder / (key + ".request.json"))
                wire = req["messages"]
                ns = ""
                if key in ids(arm):
                    ns = (
                        f"generic|candidate|{j:02}"
                        if arm == "G"
                        else "history|candidate|" + key
                    )
                    assert wire == messages(arm, key)
                elif key == "merge":
                    ns = "merge|" + arm
                    assert wire in variants
                else:
                    ns = "repair|" + arm
                    assert wire == [
                        contract(),
                        {
                            "role": "user",
                            "content": prompt("repair")
                            + "\n"
                            + prompt("merge")
                            + "\nOriginal output:\n"
                            + origin_raw
                            + "\nSchema error: "
                            + struct_error,
                        },
                    ]
                s = actual(ns)
                assert req["seed"] == s["actual"]
                rsp, m = generate(folder, key, wire, s["actual"], 16384)
                ch = rsp["choices"][0]
                raw = ch["message"]["content"]
                assert (
                    m["usage"] == rsp["usage"]
                    and m["timings"] == rsp["timings"]
                    and m["finish"] == ch["finish_reason"] == "stop"
                )
                assert (
                    not ch["message"].get("reasoning_content")
                    and m["counted"] == m["usage"]["prompt_tokens"]
                )
                assert (
                    read(folder / (key + ".dispatch.json"))["request_sha256"]
                    == filehash(folder / (key + ".request.json"))
                    == m["request_sha256"]
                )
                assert not any(
                    k in req for k in ("tools", "response_format", "stop")
                ) and all(req[k] == v for k, v in SAMPLING.items())
                receipts.append(
                    dict(
                        arm=arm,
                        stage=key if key in ("merge", "repair") else "candidate",
                        **m,
                        seed_namespace=ns,
                        raw_seed=s["raw"],
                        ordinary_content_sha256=sha(raw.encode()),
                        messages_sha256=digest(wire),
                        source_scope=key
                        if key in ids("L")
                        else "five normal guards plus admitted L"
                        if arm == "L" and key == "merge"
                        else "own output and schema"
                        if key == "repair"
                        else "generic only",
                    )
                )
                if key in ids(arm):
                    recorded = read(learning(arm) / (key + ".json"))
                    try:
                        data = unpack(raw)
                        issues = evidence(arm, key, data)
                    except (ValueError, TypeError):
                        data = {}
                        issues = ["malformed_candidate"]
                    assert data == recorded["data"] and issues == recorded["issues"]
                    entries.append(inspect_candidate(arm, key))
                else:
                    doc = None
                    error = None
                    valid = False
                    try:
                        doc = unpack(raw)
                        merged(doc, set(eligible))
                        valid = True
                    except (ValueError, TypeError) as exc:
                        error = str(exc)
                    if key == "merge":
                        origin_raw = raw
                        struct_error = error
                    rr = doc.get("rules", []) if isinstance(doc, dict) else []
                    map_ids = [
                        v
                        for item in rr
                        if isinstance(item, dict)
                        for v in (item.get("source_ids") or [])
                    ]
                    merge_status.append(
                        dict(
                            call=key,
                            parseable=doc is not None,
                            valid_fields_and_lineage=valid,
                            error=error,
                            parsed_rule_count=len(rr) if doc is not None else None,
                            unadmitted_references=sum(
                                v not in eligible for v in map_ids
                            ),
                            unadmitted_reference_digests=[
                                digest(v) for v in map_ids if v not in eligible
                            ],
                            valid_empty=valid and not rr,
                        )
                    )
            merged_path = learning(arm) / "consolidated.json"
            out[arm] = dict(
                admitted=list(eligible),
                calls=merge_status,
                consolidated=merged_path.exists(),
                body_tokens=read(merged_path)["tokens"]
                if merged_path.exists()
                else None,
                guarded=arm == "L",
                guard_text=(
                    "all five complete"
                    if read(folder / "merge.request.json")["messages"] == variants[0]
                    else "windows"
                )
                if arm == "L"
                else None,
            )
    jsonl(R / "learning_receipts.redacted.jsonl", receipts)
    jsonl(R / "learning_admission.jsonl", entries)
    save(R / "asset_comparison.json", out)
    dest = R / "learning_replay.json"
    if not dest.exists():
        save(
            dest,
            dict(
                start_utc=started,
                end_utc=now(),
                wall_s=time.perf_counter() - t,
                requests=len(receipts),
                source_receipts=read(P / "source_import.lock.json")["model_receipts"],
                real_model_transports=0,
                verified=[
                    "actual requests and responses and dispatch bytes",
                    "role-correct ordinary messages and full guard inclusion",
                    "seed and full physical context budget",
                    "output ordinary channel and finish_reason",
                    "candidate evidence and lineage",
                    "individual timings and usage",
                ],
            ),
        )
    return out


if __name__ == "__main__":
    run()
