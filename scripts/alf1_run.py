"""Single-owner local scheduler. A model turn or uncertain environment step is never redrawn."""

import sys
import time
import subprocess
from contextlib import ExitStack
import requests

from alf0_actor import advance, initial, parse, settle
from alf0_model import Technical, attest, generate, hermetic, listeners
from alf0_run import replay
from alf1_common import (
    GUIDE,
    IMAGE,
    P,
    R,
    ROOT,
    W,
    Worker,
    aggregate_gate,
    digest,
    events,
    exclusive,
    filehash,
    now,
    read,
    run_seed,
    save,
    schedule,
    seal,
    slot,
    update,
    visible,
)
from alf1_gates import diagnostic_selection, refused
from alf1_server import server


def freeze():
    if (P / "freeze.json").exists():
        verify_freeze()
        return
    assert not (W / "episodes").exists() and not listeners()
    check = read(R / "preflight.json")
    assert check["offload"] == 37 and check["cached_response_reused_offline"]
    assert read(R / "engineering_checks.json")["passed"]
    assert [s["run"] for s in read(P / "sample_manifest.json")["queue"]] == schedule()
    files = [
        *(
            P / p
            for p in (
                "sample_manifest.json",
                "exposure_audit.json",
                "model.lock.json",
                "environment.lock.json",
                "data.lock.json",
                "prompt.txt",
                "plan.json",
            )
        ),
        ROOT / "docs/alf1" / GUIDE,
        *(
            ROOT / "scripts" / ("alf1_" + s + ".py")
            for s in ("common", "prepare", "server", "gates", "run")
        ),
        ROOT / "tests/test_alf1.py",
        R / "preflight.json",
        R / "engineering_checks.json",
    ]
    files += [ROOT / p for p in read(ROOT / "protocol/alf0/freeze.json")["files"]]
    files += [
        ROOT / "scripts" / p
        for p in [
            "analyze_alf0.py",
            "fd9_qwen_common.py",
            "fd9_qwen_model.py",
            "experiment_runtime/scheduler.py",
        ]
    ]
    save(
        P / "freeze.json",
        dict(
            utc=now(),
            files={p.relative_to(ROOT).as_posix(): filehash(p) for p in files},
            old_release=filehash(ROOT / "reports/alf0/manifest.json"),
            selected_map_sha256=filehash(W / "selected/selected.json"),
            empty_formal_workspace=True,
        ),
    )


def verify_freeze():
    f = read(P / "freeze.json")
    for name, h in f["files"].items():
        assert filehash(ROOT / name) == h, name
    assert filehash(W / "selected/selected.json") == f["selected_map_sha256"]
    assert (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
        ).strip()
        == read(P / "environment.lock.json")["image_id"]
    )


def act(worker, dest, ident, op, cmd, before):
    if op != "action":
        return before, 0.0
    marker = dest / (ident + ".send.json")
    if marker.exists():
        raise Technical("uncertain_environment_step")
    save(marker, dict(id=ident, command=cmd, before=digest(before)))
    t = time.perf_counter()
    return worker.call("step", command=cmd), time.perf_counter() - t


def episode(spec, model):
    run, case = spec["run"], spec["case"]
    dest = W / "episodes" / run
    result = dest / "result.json"
    if result.exists():
        return read(result)
    dest.mkdir(parents=True, exist_ok=True)
    start = dest / "started.json"
    if not start.exists():
        save(
            start,
            dict(
                utc=now(),
                spec=spec,
                freeze=filehash(P / "freeze.json"),
                run_seed=run_seed(spec["namespace"])["actual"],
            ),
        )
    record = read(start)
    assert record["spec"] == spec
    t0 = time.perf_counter()
    trace = events(run)
    steps = sum(e["kind"] == "action" for e in trace)
    status = fault = None
    system = None
    try:
        with Worker(run) as worker, ExitStack() as stack:
            if (dest / "reset.json").exists():
                base = read(dest / "reset.json")
                cur = replay(worker, case, base, trace)
                save(
                    dest / ("resume-" + str(time.time_ns()) + ".json"),
                    dict(utc=now(), steps=steps, decisions=len(trace)),
                )
            else:
                cur = base = worker.call("reset", case=case)
                save(dest / "reset.json", base)
            assert base == read(W / "prep/resets" / (case + ".json"))
            wire = initial(base)
            for e in trace:
                assert digest(wire) == e["prefix_sha256"]
                wire = advance(wire, e["raw"], e["kind"], e["after"])
            if trace:
                status = settle(cur, len(trace), steps, trace[-1]["kind"])
            source = events(spec["source"]) if spec["phase"] == "prefix" else []
            for i in range(len(trace) + 1, 51):
                if status:
                    break
                ident = f"d{i:03}"
                before = cur
                req = visible(wire, before, spec["arm"])
                seed_info = run_seed(spec["namespace"], i)
                t = time.perf_counter()
                if i <= spec.get("forced_through", 0):
                    prior = source[i - 1]
                    assert prior["prefix_sha256"] == digest(wire) and prior[
                        "before_sha256"
                    ] == digest(before)
                    raw, op, cmd = prior["raw"], prior["kind"], prior["command"]
                    provenance = (
                        "forced_action"
                        if i == spec["forced_through"]
                        else "common_prefix"
                    )
                    metadata = dict(
                        source_run=spec["source"],
                        source_event_sha256=digest(prior),
                        seed=None,
                        request_sha256=None,
                        response_sha256=None,
                    )
                else:
                    if system is None:
                        system = stack.enter_context(
                            server(run, model["layers"], model["context"])
                        )
                        assert (
                            system["offloaded"] == 37
                            and system["args"][3:] == model["argv"]
                            and system["defaults"] == model["defaults"]
                        )
                    response, meta = generate(
                        dest / "http", ident, req, seed_info["actual"], model["context"]
                    )
                    choice = response["choices"][0]
                    raw = choice["message"].get("content") or ""
                    op, cmd = parse(choice)
                    provenance = "model"
                    metadata = dict(
                        seed=seed_info,
                        request_sha256=meta["request_sha256"],
                        response_sha256=meta["response_sha256"],
                    )
                cur, env_s = act(worker, dest, ident, op, cmd, before)
                if provenance != "model":
                    assert cur == source[i - 1]["after"]
                steps += int(op == "action")
                event = dict(
                    id=ident,
                    run=run,
                    decision=i,
                    steps=steps,
                    origin=provenance,
                    raw=raw,
                    kind=op,
                    command=cmd,
                    prefix_sha256=digest(wire),
                    visible_sha256=digest(req),
                    before_sha256=digest(before),
                    after=cur,
                    admissible_before=(cmd in before["admissible"]) if cmd else None,
                    env_s=env_s,
                    seconds_before_event_write=time.perf_counter() - t,
                    previous_event=digest(trace[-1]) if trace else digest(base),
                    **metadata,
                )
                tw = time.perf_counter()
                save(dest / (ident + ".event.json"), event)
                save(
                    dest / (ident + ".write.json"),
                    dict(seconds=time.perf_counter() - tw),
                )
                trace.append(event)
                status = settle(cur, i, steps, op)
                wire = advance(wire, raw, op, cur)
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
        raise RuntimeError("Missing terminal outcome")
    row = dict(
        **spec,
        study="ALF1",
        status=status,
        fault=fault,
        decisions=len(trace),
        steps=steps,
        rejected=sum(refused(e) for e in trace),
        won=None if status == "technical_unknown" else trace[-1]["after"]["won"],
        reset_sha256=filehash(dest / "reset.json")
        if (dest / "reset.json").exists()
        else None,
        start_utc=record["utc"],
        end_utc=now(),
        last_invocation_s=time.perf_counter() - t0,
        run_seed=record["run_seed"],
        world_seed=1729,
        source_hashes=[filehash(f) for f in sorted(dest.glob("d*.event.json"))],
    )
    save(result, row)
    return row


def sealed(name):
    doc = read(P / (name + ".json"))
    for run, h in doc["files"].items():
        assert filehash(W / "episodes" / run / "result.json") == h
    return [read(W / "episodes" / run / "result.json") for run in doc["files"]]


def run_queue(specs, name):
    model = read(P / "model.lock.json")
    for spec in specs:
        update(W / "progress.json", dict(stage=name, run=spec["run"], utc=now()))
        r = episode(spec, model)
        print(r["run"], r["status"], r["decisions"], r["fault"] or "", flush=True)
        if r["status"] == "technical_unknown" and (
            not r["decisions"]
            or r["fault"].startswith(("OSError", "RuntimeError", "AssertionError"))
        ):
            raise RuntimeError(
                "Examine infrastructure fault before continuing: " + r["run"]
            )
    seal(
        P / (name + ".json"),
        {s["run"]: W / "episodes" / s["run"] / "result.json" for s in specs},
    )
    update(W / "progress.json", dict(stage=name, run=None, utc=now()))
    assert not listeners()


def coordinate(command):
    hermetic()
    with exclusive():
        if command == "freeze":
            freeze()
            return
        verify_freeze()
        queue = [slot(n) for n in schedule()]
        if command == "core":
            attest()
            run_queue(queue[:90], "core_seal")
        elif command == "reserve-gate":
            rows = sealed("core_seal")
            assert len(rows) == 90
            g = aggregate_gate(
                rows,
                systematic_fault=any(r["status"] == "technical_unknown" for r in rows),
            )
            dest = P / "reserve_gate.json"
            if not dest.exists():
                save(
                    dest,
                    dict(utc=now(), core_sha256=filehash(P / "core_seal.json"), **g),
                )
            assert all(read(dest)[k] == v for k, v in g.items())
        elif command == "reserve":
            sealed("core_seal")
            g = read(P / "reserve_gate.json")
            assert g["core_sha256"] == filehash(P / "core_seal.json") and g[
                "decision"
            ] in {"open", "closed"}
            if g["decision"] == "open":
                attest()
                run_queue(queue[90:], "reserve_seal")
            active = queue if g["decision"] == "open" else queue[:90]
            seal(
                P / "main_seal.json",
                {s["run"]: W / "episodes" / s["run"] / "result.json" for s in active},
            )
        elif command == "diagnostic-gate":
            rows = sealed("main_seal")
            gate = diagnostic_selection(rows)
            dest = P / "diagnostic_gate.json"
            if not dest.exists():
                save(
                    dest,
                    dict(utc=now(), main_sha256=filehash(P / "main_seal.json"), **gate),
                )
            assert all(read(dest)[k] == v for k, v in gate.items())
        elif command == "diagnostics":
            sealed("main_seal")
            gate = read(P / "diagnostic_gate.json")
            assert gate["main_sha256"] == filehash(P / "main_seal.json")
            assert (
                len(gate["queue"]) <= 12
                and diagnostic_selection(sealed("main_seal"))["queue"] == gate["queue"]
            )
            if gate["queue"]:
                attest()
            run_queue(gate["queue"], "diagnostic_seal")
        else:
            raise ValueError(command)


if __name__ == "__main__":
    coordinate(sys.argv[1])
