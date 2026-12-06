"""Offline R1/R2 transport reconstruction and official first-attempt slot accounting."""

from unittest.mock import patch
from alf0_model import SAMPLING, generate
from alf2r_common import P, R, W, digest, filehash, jsonl, lines, read
from alf2r_diag import order, score, wire as diag_wire
from alf2r_learn import bindings, ids, parse, source_view, wire as candidate_wire
from alf2r_local import turn_seed


def learning_replay():
    recs = []
    diagnostics = read(P / "wire_plan.json")["diagnostics"]
    plan = read(P / "wire_plan.json")["proposals"]
    rep = read(P / "representation_decision.json")["representation"]
    summary = lines(R / "diagnostic_results.jsonl")
    with patch(
        "alf0_model.server_request",
        side_effect=AssertionError("confirmed local receipts only"),
    ):
        for stage, items in (
            ("diagnostics", order()),
            ("proposals", [(c, a) for a in ("G", "L") for c in ids(a)]),
        ):
            for c, a in items:
                if stage == "diagnostics":
                    label = c + "-" + a
                    spec = diagnostics[label]
                    wire = diag_wire(c, a, spec["compact"])
                    ns = "diag|" + c
                else:
                    label = c
                    spec = plan[c]["G" if a == "G" else rep]
                    wire = candidate_wire(a, c, spec["representation"], spec["compact"])
                    ns = "proposal|" + c
                dest = W / stage / label
                confirm = read(dest / "confirmation.json")
                expected = turn_seed(ns)
                assert (
                    confirm["wire"] == digest(wire) == spec["wire"]
                    and confirm["seed"] == expected
                )
                if confirm["status"] != "confirmed":
                    recs.append(
                        dict(
                            label=label,
                            stage=stage,
                            arm=a,
                            status=confirm["status"],
                            fault=confirm["fault"],
                        )
                    )
                    continue
                rsp, m = generate(
                    dest / "http", "call", wire, expected["actual"], 16384
                )
                req = read(dest / "http/call.request.json")
                raw = rsp["choices"][0]["message"]["content"]
                assert (
                    raw == confirm["ordinary"]
                    and rsp["usage"] == m["usage"]
                    and rsp["timings"] == m["timings"]
                    and m["counted"] == spec["tokens"]
                )
                assert not rsp["choices"][0]["message"].get(
                    "reasoning_content"
                ) and not set(req) & {"tools", "response_format", "stop"}
                assert (
                    read(dest / "http/call.dispatch.json")["request_sha256"]
                    == m["request_sha256"]
                    == filehash(dest / "http/call.request.json")
                )
                assert (
                    all(req[k] == v for k, v in SAMPLING.items())
                    and m["remote_model_requests"] == 0
                )
                if stage == "diagnostics":
                    struct, items_scored = score(c, a, raw)
                    public = next(
                        r for r in summary if r["label"] == c and r["arm"] == a
                    )
                    assert (
                        items_scored == public["items"]
                        and struct == public["structure"]
                    )
                else:
                    parsed = parse(raw, a)
                    doc = read(dest / "candidate.json")
                    assert parsed == doc["parsed"]
                    present = (
                        source_view(c, spec["representation"], spec["compact"])[1]
                        if a == "L"
                        else set()
                    )
                    b, err = bindings(a, c, parsed, present)
                    assert b == doc["bound"] and err == doc["errors"]
                recs.append(
                    dict(
                        stage=stage,
                        label=label,
                        arm=a,
                        status="confirmed",
                        ns=ns,
                        seed=expected,
                        meta_file=filehash(dest / "http/call.meta.json"),
                        request_sha256=m["request_sha256"],
                        response_sha256=m["response_sha256"],
                        messages_sha256=digest(wire),
                        ordinary_sha256=digest(raw),
                        usage=m["usage"],
                        timings=m["timings"],
                        http_s=m["http_s"],
                        start=m["start_utc"],
                        end=m["end_utc"],
                        write_s=m["request_and_dispatch_write_s"]
                        + m["response_write_s"],
                        finish=m["finish"],
                    )
                )
    jsonl(R / "learning_receipts.redacted.jsonl", recs)
    return recs


def slate():
    assert (P / "main_seal.json").exists()
    asset = read(P / "asset_freeze.json")
    inherited = read(P / "inherited_sample.lock.json")
    by = {r["run"]: r for r in lines(R / "task_results.jsonl")}
    entries = []
    for s in inherited["queue"]:
        real = next((e for e in asset["queue"] if e["original_slot"] == s["run"]), None)
        if real is None:
            entries.append(
                dict(
                    case=s["case"],
                    original_slot=s["run"],
                    arm=s["arm"],
                    run=None,
                    status="not_started_no_asset",
                    official_won=None,
                    decisions=None,
                    steps=None,
                )
            )
        else:
            row = by[real["run"]]
            assert row["system_sha256"] == asset["systems"][row["arm"]]
            entries.append(
                dict(
                    case=s["case"],
                    original_slot=s["run"],
                    arm=row["arm"],
                    run=row["run"],
                    status=row["status"],
                    official_won=row["won"],
                    decisions=row["decisions"],
                    steps=row["steps"],
                    result_sha256=row["source_result_sha256"],
                )
            )
    jsonl(R / "slot_disposition.jsonl", entries)
    return entries


if __name__ == "__main__":
    learning_replay()
    if (R / "task_results.jsonl").exists():
        slate()
