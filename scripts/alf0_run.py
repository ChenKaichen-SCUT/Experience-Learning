"""Frozen sequential ALF0 coordinator. Replay only confirmed commands into a fresh world."""

import msvcrt
import subprocess
import time
from contextlib import contextmanager

import requests
from alf0_actor import advance, initial, parse, settle
from alf0_common import (
    P,
    R,
    ROOT,
    W,
    QUEUE,
    digest,
    filehash,
    now,
    read,
    save,
    seed,
    update,
)
from alf0_env import Worker
from alf0_model import Technical, attest, generate, hermetic, listeners, server


@contextmanager
def exclusive():
    W.mkdir(parents=True, exist_ok=True)
    with (W / "coordinator.lock").open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def frozen_files():
    return [
        *sorted((ROOT / "scripts").glob("alf0*.py")),
        ROOT / "scripts/alf0.Dockerfile",
        ROOT / "scripts/alf0.Dockerfile.dockerignore",
        ROOT / "tests/test_alf0.py",
        *[
            P / p
            for p in (
                "prompt.txt",
                "score_rules.md",
                "plan.json",
                "sample_manifest.json",
                "model.lock.json",
                "environment.lock.json",
                "data.lock.json",
            )
        ],
    ]


def freeze():
    if (W / "episodes").exists():
        raise RuntimeError("Formal workspace already exists")
    attest()
    e = read(R / "environment_checks.json")
    h = read(R / "hardware_preflight.json")
    assert (
        e["real_official_win"] and not e["negative_won"] and h["smoke_admissible"] >= 1
    )
    assert read(P / "sample_manifest.json")["queue"] == QUEUE
    assert not listeners()
    test = read(R / "engineering_checks.json")
    assert test["passed"] and all(test["checks"].values())
    files = {p.relative_to(ROOT).as_posix(): filehash(p) for p in frozen_files()}
    save(
        P / "freeze.json",
        dict(
            utc=now(),
            files=files,
            engineering={
                p.name: filehash(p)
                for p in [
                    R / "environment_checks.json",
                    R / "engineering_checks.json",
                    R / "hardware_preflight.json",
                ]
            },
            sampling_basis="predeclared path rank; no formal outputs at freeze",
        ),
    )


def verify_freeze():
    for p, h in read(P / "freeze.json")["files"].items():
        if filehash(ROOT / p) != h:
            raise RuntimeError("Frozen file changed: " + p)
    image = subprocess.check_output(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            read(P / "environment.lock.json").get(
                "image_tag", "local/alf0-text:aaba687"
            ),
        ],
        text=True,
    ).strip()
    assert image == read(P / "environment.lock.json")["image_id"]


def replay(worker, case, base, events):
    cur = worker.call("reset", case=case)
    assert cur == base, "Reset diverged"
    for ev in events:
        assert digest(cur) == ev["before_sha256"]
        if ev["kind"] == "action":
            cur = worker.call("step", command=ev["command"])
        assert cur == ev["after"], "Confirmed transition diverged"
    return cur


def episode(run, model):
    case, repeat = run.split("-")
    dest = W / "episodes" / run
    result = dest / "result.json"
    if result.exists():
        return read(result)
    dest.mkdir(parents=True, exist_ok=True)
    startfile = dest / "started.json"
    if not startfile.exists():
        save(startfile, dict(utc=now(), run=run, freeze=filehash(P / "freeze.json")))
    startutc = read(startfile)["utc"]
    ticks = time.perf_counter()
    events = [read(p) for p in sorted(dest.glob("d*.event.json"))]
    steps = sum(e["kind"] == "action" for e in events)
    status = None
    fault = None
    try:
        with Worker(run) as e:
            if (dest / "reset.json").exists():
                reset = read(dest / "reset.json")
                t = time.perf_counter()
                obs = replay(e, case, reset, events)
                save(
                    dest / ("resume-" + str(time.time_ns()) + ".json"),
                    dict(
                        utc=now(),
                        decisions=len(events),
                        steps=steps,
                        seconds=time.perf_counter() - t,
                    ),
                )
            else:
                reset = e.call("reset", case=case)
                save(dest / "reset.json", reset)
                obs = reset
            if repeat == "r2":
                assert reset == read(W / "episodes" / (case + "-r1") / "reset.json")
            wire = initial(reset)
            for ev in events:
                assert digest(wire) == ev["prefix_sha256"]
                wire = advance(wire, ev["raw"], ev["kind"], ev["after"])
            if events:
                status = settle(obs, len(events), steps, events[-1]["kind"])
            if not status:
                with server(run, model["layers"], model["context"]) as placement:
                    assert placement["offloaded"] == model["offloaded"]
                    for i in range(len(events) + 1, 51):
                        ident = f"d{i:03d}"
                        used_seed = seed(
                            "ALF0-v1|" + run.replace("-", "|") + "|" + ident
                        )
                        t = time.perf_counter()
                        response, meta = generate(
                            dest / "http",
                            ident,
                            wire,
                            used_seed["actual"],
                            model["context"],
                        )
                        ch = response["choices"][0]
                        raw = ch["message"].get("content") or ""
                        kind, cmd = parse(ch)
                        before = obs
                        step_time = 0.0
                        if kind == "action":
                            marker = dest / (ident + ".send.json")
                            if marker.exists():
                                raise Technical("uncertain_environment_step")
                            save(
                                marker,
                                dict(id=ident, command=cmd, before=digest(before)),
                            )
                            t1 = time.perf_counter()
                            obs = e.call("step", command=cmd)
                            step_time = time.perf_counter() - t1
                            steps += 1
                        event = dict(
                            id=ident,
                            run=run,
                            decision=i,
                            steps=steps,
                            seed=used_seed,
                            prefix_sha256=digest(wire),
                            request_sha256=meta["request_sha256"],
                            response_sha256=meta["response_sha256"],
                            raw=raw,
                            kind=kind,
                            command=cmd,
                            admissible_before=(cmd in before["admissible"])
                            if cmd
                            else None,
                            before_sha256=digest(before),
                            after=obs,
                            env_s=step_time,
                            seconds_before_event_write=time.perf_counter() - t,
                        )
                        sw = time.perf_counter()
                        save(dest / (ident + ".event.json"), event)
                        save(
                            dest / (ident + ".write.json"),
                            dict(seconds=time.perf_counter() - sw),
                        )
                        events.append(event)
                        status = settle(obs, i, steps, kind)
                        if status:
                            break
                        wire = advance(wire, raw, kind, obs)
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
    if not status:
        raise RuntimeError("Missing terminal receipt")
    rec = dict(
        run=run,
        case=case,
        repeat=repeat,
        status=status,
        fault=fault,
        start_utc=startutc,
        end_utc=now(),
        last_invocation_s=time.perf_counter() - ticks,
        decisions=len(events),
        steps=steps,
        won=events[-1]["after"]["won"]
        if events and status != "technical_unknown"
        else None,
        source_hashes=[filehash(p) for p in sorted(dest.glob("d*.event.json"))],
    )
    save(result, rec)
    return rec


def run_all():
    hermetic()
    with exclusive():
        verify_freeze()
        attest()
        lock = read(P / "model.lock.json")
        for i, run in enumerate(QUEUE):
            update(W / "progress.json", dict(current=run, earlier=QUEUE[:i]))
            already_closed = (W / "episodes" / run / "result.json").is_file()
            r = episode(run, lock)
            print(
                run,
                r["status"],
                r["decisions"],
                r["steps"],
                r["fault"] or "",
                flush=True,
            )
            if (
                not already_closed
                and r["status"] == "technical_unknown"
                and (
                    not r["decisions"]
                    or r["fault"].startswith(
                        ("OSError", "RuntimeError", "AssertionError")
                    )
                )
            ):
                raise RuntimeError(
                    "Inspect technical fault before admitting another game"
                )
        save(
            W / "seal.json",
            dict(
                utc=now(),
                freeze_sha256=filehash(P / "freeze.json"),
                runs={
                    run: filehash(W / "episodes" / run / "result.json") for run in QUEUE
                },
            ),
        )
        update(W / "progress.json", dict(current=None, completed=QUEUE))
    assert not listeners()


if __name__ == "__main__":
    import sys

    {"freeze": freeze, "run": run_all}[sys.argv[1]]()
