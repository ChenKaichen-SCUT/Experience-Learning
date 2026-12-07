"""Rebuild every new wire offline and replay all actual commands in fresh official workers."""

import time
from unittest.mock import patch
from alf0_actor import parse, settle
from alf0_model import SAMPLING, generate, hermetic
from alf1_common import seal
from alf3_common import (
    ARMS,
    P,
    R,
    W,
    Worker,
    digest,
    events,
    exclusive,
    filehash,
    now,
    read,
    save,
    sample_seed,
    schedule,
    sha,
)
from alf3_probe import prefix
from alf3_run import verify
from alf3_wire import Dialogue


def verify_event(folder, e, dialog, cur, previous, steps, worker, ns, identifier, idx):
    ident = f"d{idx:03}"
    assert (
        e["decision"] == idx
        and e["id"] == ident
        and e["previous_event"] == previous
        and e["before_sha256"] == digest(cur)
    )
    wire, block, info = dialog.prepared()
    assert all(e[k] == v for k, v in info.items()) and e["prefix_sha256"] == digest(
        dialog.raw
    )
    source = folder / (ident + ".state.json")
    if block is not None:
        past = read(source)
        assert (
            past["block"] == block
            and digest(past["fields"]) == digest(dialog.record.extract())
            and past["sources"] == info["source_evidence_ids"]
        )
        assert (
            all(int(v) < idx for v in past["sources"])
            and e["state_tokens"] > 0
            and wire[-1]["content"] == dialog.raw[-1]["content"] + "\n\n" + block
        )
    else:
        assert not source.exists() and e["state_tokens"] == 0 and wire == dialog.raw
    seed = sample_seed(ns, identifier, idx)
    assert e["seed"] == seed
    rsp, m = generate(folder / "http", ident, wire, seed["actual"], 16384)
    req = read(folder / "http" / (ident + ".request.json"))
    assert (
        req["messages"] == wire
        and all(req[k] == v for k, v in SAMPLING.items())
        and not set(req) & {"tools", "stop", "response_format"}
    )
    assert (
        e["request_sha256"] == m["request_sha256"]
        and e["response_sha256"] == m["response_sha256"]
    )
    assert e["system_sha256"] == sha(wire[0]["content"].encode()) and e[
        "asset_freeze_sha256"
    ] == filehash(P / "freeze.json")
    assert (
        m["usage"] == rsp["usage"]
        and m["timings"] == rsp["timings"]
        and not m["remote_model_requests"]
    )
    kind, cmd = parse(rsp["choices"][0])
    assert (kind, cmd) == (e["kind"], e["command"]) and e["raw"] == (
        rsp["choices"][0]["message"].get("content") or ""
    )
    marker = folder / (ident + ".send.json")
    if kind == "action":
        assert read(marker)["before"] == digest(cur) and read(marker)["command"] == cmd
        assert e["admissible_before"] == (cmd in cur["admissible"])
        cur = worker.call("step", command=cmd)
        steps += 1
    else:
        assert not marker.exists()
    assert cur == e["after"] and steps == e["steps"]
    dialog.add(e)
    return cur, steps, digest(e)


def main():
    hermetic()
    start = time.perf_counter()
    sutc = now()
    assert (P / "main_seal.json").exists()
    verify()
    probe_plan = read(P / "probe_plan.json")["prefixes"]
    formal = read(P / "main_seal.json")["files"]
    local = read(P / "probe_seal.json")["files"]
    specs = [
        ("probe", s["probe"] + "-" + a, s, a) for s in probe_plan for a in ARMS
    ] + [("formal", s["run"], s, s["arm"]) for s in schedule()]
    rows = []
    with (
        exclusive(),
        patch(
            "alf0_model.server_request",
            side_effect=AssertionError("replay cannot dispatch to a model"),
        ),
    ):
        for typ, run, s, arm in specs:
            dest = W / "verification" / (run + ".json")
            folder = W / ("episodes" if typ == "formal" else "probes") / run
            h = (formal if typ == "formal" else local)[run]
            assert filehash(folder / "result.json") == h
            if not dest.exists():
                tick = time.perf_counter()
                with Worker(
                    "independent-" + run, "new" if typ == "formal" else "prefix"
                ) as env:
                    row = read(folder / "result.json")
                    if typ == "formal":
                        case = s["case"]
                        base = env.call("reset", case=case)
                        assert (
                            base
                            == read(folder / "reset.json")
                            == read(W / "custodian" / (case + ".json"))
                        )
                        cur = base
                        dialog = Dialogue(base, arm)
                        prev = digest(base)
                        steps = 0
                        offset = 0
                        ns = "eval"
                        ident = case
                        past_steps = 0
                    else:
                        base, past, cur, dialog = prefix(s, arm, env)
                        prev = digest(past[-1])
                        offset = len(past)
                        steps = past_steps = s["prior_steps"]
                        ns = "probe"
                        ident = s["probe"]
                    es = events(folder)
                    status = None
                    for i, e in enumerate(es, offset + 1):
                        assert not status
                        if typ == "formal":
                            assert (
                                filehash(folder / (e["id"] + ".event.json"))
                                == row["source_hashes"][i - 1]
                            )
                        else:
                            assert (
                                filehash(folder / (e["id"] + ".event.json"))
                                == row["event"]
                            )
                        cur, steps, prev = verify_event(
                            folder, e, dialog, cur, prev, steps, env, ns, ident, i
                        )
                        status = settle(cur, i, steps, e["kind"])
                    assert cur["won"] == row["won"] and len(
                        list((folder / "http").glob("*.dispatch.json"))
                    ) == len(es)
                    if typ == "formal":
                        assert (
                            status == row["status"]
                            and row["steps"] == steps
                            and row["decisions"] == len(es)
                        )
                    else:
                        assert (
                            row["steps"] == steps - past_steps
                            and len(es) == 1
                            and digest(cur) == row["after"]
                        )
                save(
                    dest,
                    dict(
                        utc=now(),
                        run=run,
                        phase=typ,
                        decisions=len(es),
                        steps=steps - past_steps,
                        replayed_prefix_steps=past_steps,
                        official_won=cur["won"],
                        result_sha256=h,
                        reset_sha256=digest(base),
                        end_chain=prev,
                        state_blocks=sum(e["state_sha256"] is not None for e in es),
                        full_ordered_menu_and_return=True,
                        seconds=time.perf_counter() - tick,
                    ),
                )
            r = read(dest)
            assert r["result_sha256"] == h
            rows.append(r)
            if len(rows) % 16 == 0:
                print("independently replayed", len(rows), flush=True)
    dest = R / "replay_verification.json"
    if not dest.exists():
        save(
            dest,
            dict(
                start_utc=sutc,
                end_utc=now(),
                wall_s=time.perf_counter() - start,
                runs=rows,
                model_transports=0,
                totals={
                    phase: {
                        k: sum(r[k] for r in rows if r["phase"] == phase)
                        for k in (
                            "decisions",
                            "steps",
                            "replayed_prefix_steps",
                            "state_blocks",
                        )
                    }
                    for phase in ("probe", "formal")
                },
            ),
        )
    seal(
        P / "replay_seal.json",
        {r["run"]: W / "verification" / (r["run"] + ".json") for r in rows},
    )


if __name__ == "__main__":
    main()
