"""Single GPU, independent first attempts, immutable official feedback."""

import sys
import time
from contextlib import ExitStack
import requests
from alf0_actor import advance, parse, settle
from alf0_model import Technical, attest, generate, hermetic, listeners
from alf0_run import replay
from alf1_run import act
from alf1_common import seal
from alf2r_local import serving
from alf2r_common import (
    ROOT,
    CASES,
    P,
    W,
    W2,
    Worker,
    actual,
    digest,
    events,
    exclusive,
    filehash,
    initial_wire,
    now,
    queue,
    read,
    save,
    sha,
    system,
    update,
    verify_files,
)


def verify_assets():
    verify_files(P / "freeze.json")
    verify_files(P / "asset_freeze.json")
    assert read(ROOT / "protocol/alf2/stage_stop.json")["new_game_resets"] == 0
    assets = read(P / "asset_freeze.json")
    assert bool("L" in assets["arms"]) != bool("T" in assets["arms"])
    assert all(s["arm"] in assets["arms"] for s in queue())
    if "T" in assets["arms"]:
        assert filehash(W / "assets/T.md") == assets["assets"]["T"]["sha256"]
    assert (
        filehash(W2 / "selected/selected.json")
        == read(P / "freeze.json")["selected_sha256"]
    )
    assert read(P / "asset_freeze.json")["systems"] == {
        a: sha(system(a).encode()) for a in read(P / "asset_freeze.json")["arms"]
    }


def resets():
    for case in CASES:
        dest = W / "custodian" / (case + ".json")
        if not dest.exists():
            with Worker("custody-" + case) as e:
                ob = e.call("reset", case=case)
                assert not ob["won"] and not ob["done"]
                save(dest, ob)
    seal(P / "reset_seal.json", {c: W / "custodian" / (c + ".json") for c in CASES})


def decide(dest, run, wire, cur, i, ns, steps, previous, worker, assets):
    ident = f"d{i:03}"
    seed = actual(ns, i)
    t = time.perf_counter()
    rsp, m = generate(dest / "http", ident, wire, seed["actual"], 16384)
    choice = rsp["choices"][0]
    raw = choice["message"].get("content") or ""
    op, cmd = parse(choice)
    after, seconds = act(worker, dest, ident, op, cmd, cur)
    e = dict(
        id=ident,
        run=run,
        decision=i,
        steps=steps + int(op == "action"),
        origin="model",
        raw=raw,
        kind=op,
        command=cmd,
        seed=seed,
        prefix_sha256=digest(wire),
        visible_sha256=digest(wire),
        before_sha256=digest(cur),
        after=after,
        admissible_before=(cmd in cur["admissible"]) if cmd else None,
        env_s=seconds,
        seconds_before_event_write=time.perf_counter() - t,
        previous_event=previous,
        request_sha256=m["request_sha256"],
        response_sha256=m["response_sha256"],
        system_sha256=sha(wire[0]["content"].encode()),
        asset_freeze_sha256=assets,
    )
    t = time.perf_counter()
    save(dest / (ident + ".event.json"), e)
    save(dest / (ident + ".write.json"), dict(seconds=time.perf_counter() - t))
    return e


def episode(spec):
    run, case, arm = spec["run"], spec["case"], spec["arm"]
    dest = W / "episodes" / run
    if (dest / "result.json").exists():
        return read(dest / "result.json")
    assets = filehash(P / "asset_freeze.json")
    if not (dest / "started.json").exists():
        save(dest / "started.json", dict(utc=now(), spec=spec, assets=assets))
    start = read(dest / "started.json")
    assert start["spec"] == spec and start["assets"] == assets
    history = events(dest)
    steps = sum(e["kind"] == "action" for e in history)
    status = fault = None
    t = time.perf_counter()
    base = read(W / "custodian" / (case + ".json"))
    try:
        with Worker(run) as worker, ExitStack() as stack:
            cur = replay(worker, case, base, history)
            if (dest / "reset.json").exists():
                assert read(dest / "reset.json") == base
                save(
                    dest / ("resume-" + str(time.time_ns()) + ".json"),
                    dict(utc=now(), decisions=len(history)),
                )
            else:
                save(dest / "reset.json", base)
            wire = initial_wire(base, arm)
            prev = digest(base)
            for e in history:
                assert (
                    e["prefix_sha256"] == digest(wire) and e["previous_event"] == prev
                )
                wire = advance(wire, e["raw"], e["kind"], e["after"])
                prev = digest(e)
            if history:
                status = settle(cur, len(history), steps, history[-1]["kind"])
            if status is None:
                stack.enter_context(serving(run))
            for i in range(len(history) + 1, 51):
                if status:
                    break
                e = decide(
                    dest,
                    run,
                    wire,
                    cur,
                    i,
                    spec["namespace"],
                    steps,
                    prev,
                    worker,
                    assets,
                )
                history.append(e)
                cur = e["after"]
                steps = e["steps"]
                prev = digest(e)
                status = settle(cur, i, steps, e["kind"])
                wire = advance(wire, e["raw"], e["kind"], cur)
    except (
        Technical,
        requests.RequestException,
        OSError,
        RuntimeError,
        ValueError,
        AssertionError,
    ) as exc:
        fault = type(exc).__name__ + ": " + str(exc)
        status = "technical_unknown"
    assert status
    row = dict(
        **spec,
        study="ALF2-R",
        status=status,
        fault=fault,
        decisions=len(history),
        steps=steps,
        won=None if status == "technical_unknown" else cur["won"],
        reset_sha256=digest(base),
        start_utc=start["utc"],
        end_utc=now(),
        last_invocation_s=time.perf_counter() - t,
        run_seed=actual(spec["namespace"])["actual"],
        world_seed=1729,
        asset_sha256=assets,
        system_sha256=sha(system(arm).encode()),
        source_hashes=[filehash(f) for f in sorted(dest.glob("d*.event.json"))],
    )
    save(dest / "result.json", row)
    return row


def sealed():
    seal(
        P / "main_seal.json",
        {s["run"]: W / "episodes" / s["run"] / "result.json" for s in queue()},
    )
    return [read(W / "episodes" / s["run"] / "result.json") for s in queue()]


def main():
    hermetic()
    with exclusive():
        verify_assets()
        attest()
        resets()
        for s in queue():
            update(W / "progress.json", dict(run=s["run"], utc=now()))
            r = episode(s)
            print(s["run"], r["status"], r["decisions"], r["fault"] or "", flush=True)
            if r["status"] == "technical_unknown" and (
                not r["decisions"] or not str(r["fault"]).startswith("Technical")
            ):
                raise RuntimeError(
                    "inspect infrastructure before proceeding: " + s["run"]
                )
        sealed()
        assert not listeners()
        update(W / "progress.json", dict(stage="main_sealed", utc=now()))


if __name__ == "__main__":
    main()
