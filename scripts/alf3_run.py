"""Single-owner official first attempts, byte-exact history, and one dispatch per decision."""

import sys
import time
from contextlib import ExitStack

from alf0_actor import parse, settle
from alf0_model import attest, generate, hermetic, listeners
from alf0_run import replay
from alf1_common import seal
from alf1_run import act
from alf2r_local import tokens
from alf3_common import (
    A,
    ARMS,
    BASE,
    CASES,
    GUIDE,
    P,
    R,
    ROOT,
    W,
    W2,
    WR,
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
    serving,
    sha,
    system,
    update,
    verify_files,
)
from alf3_wire import Dialogue


def freeze():
    if (P / "freeze.json").exists():
        verify()
        return
    assert not any((W / n).exists() for n in ("episodes", "custodian", "probes"))
    assert (
        read(R / "state_audit.json")["field_failures"] == 0
        and read(R / "preflight_tests.json")["passed"]
    )
    assert read(P / "sample_manifest.json")["queue"] == schedule()
    keys = {
        s["actual"]
        for arr in read(P / "sample_manifest.json")["paired_seeds"].values()
        for s in arr
    }
    probe = read(P / "probe_plan.json")["prefixes"]
    assert len(keys | {s["seed"]["actual"] for s in probe}) == 1204
    paths = [
        *P.rglob("*"),
        *A.rglob("*"),
        *(ROOT / "docs/alf3").iterdir(),
        *(ROOT / "scripts").glob("alf3_*.py"),
        *(ROOT / "tests").glob("test_alf3*.py"),
        R / "preflight_tests.json",
        R / "state_audit.json",
        R / "state_coverage.json",
        R / "state_keys_verified.jsonl",
        R / "planned_slots.jsonl",
        R / "historical_sources.jsonl",
    ]
    prior = read(ROOT / "protocol/alf2_r/freeze.json")["files"]
    paths.extend(ROOT / p for p in prior)
    paths.extend(
        (ROOT / "scripts" / s)
        for s in (
            "alf2r_common.py",
            "alf2r_local.py",
            "alf2r_server.py",
            "alf2r_metrics.py",
            "alf2r_analyze.py",
            "alf2r_memory.py",
        )
    )
    hashes = {
        p.relative_to(ROOT).as_posix(): filehash(p)
        for p in sorted(set(paths))
        if p.is_file()
    }
    save(
        P / "freeze.json",
        dict(
            utc=now(),
            base=BASE,
            files=hashes,
            selected_sha256=filehash(W / "selected/selected.json"),
            old_selected=filehash(W2 / "selected/selected.json"),
            T=filehash(WR / "assets/T.md"),
            no_new_reset=True,
            no_study_generation=True,
        ),
    )


def verify():
    verify_files(P / "freeze.json")
    lock = read(P / "freeze.json")
    assert lock["selected_sha256"] == filehash(W / "selected/selected.json") and lock[
        "old_selected"
    ] == filehash(W2 / "selected/selected.json")
    assert lock["T"] == filehash(WR / "assets/T.md") and all(
        sha(system(a).encode()) == read(A / "history.lock.json")["system_sha256"][a]
        for a in ARMS
    )


def decide(
    folder, run, dialogue, cur, d, namespace, identity, steps, previous, env, freezehash
):
    ident = f"d{d:03}"
    t = time.perf_counter()
    wire, block, info = dialogue.prepared()
    record = dialogue.record
    if record is not None:
        save(
            folder / (ident + ".state.json"),
            dict(
                block=block,
                fields=record.extract(),
                sources=info["source_evidence_ids"],
            ),
        )
    prep_s = time.perf_counter() - t
    tok_t = time.perf_counter()
    n_state = tokens(block) if block else 0
    tokenize_s = time.perf_counter() - tok_t
    seed = sample_seed(namespace, identity, d)
    rsp, meta = generate(folder / "http", ident, wire, seed["actual"], 16384)
    ch = rsp["choices"][0]
    kind, cmd = parse(ch)
    after, env_s = act(env, folder, ident, kind, cmd, cur)
    row = dict(
        id=ident,
        run=run,
        decision=d,
        steps=steps + int(kind == "action"),
        origin="model",
        raw=ch["message"].get("content") or "",
        kind=kind,
        command=cmd,
        seed=seed,
        **info,
        prefix_sha256=digest(dialogue.raw),
        visible_sha256=info["visible_wire_sha256"],
        before_sha256=digest(cur),
        after=after,
        admissible_before=cmd in cur["admissible"] if cmd else None,
        env_s=env_s,
        state_prepare_write_s=prep_s,
        state_tokenize_s=tokenize_s,
        state_tokens=n_state,
        previous_event=previous,
        request_sha256=meta["request_sha256"],
        response_sha256=meta["response_sha256"],
        system_sha256=sha(wire[0]["content"].encode()),
        asset_freeze_sha256=freezehash,
    )
    t = time.perf_counter()
    save(folder / (ident + ".event.json"), row)
    save(folder / (ident + ".write.json"), dict(seconds=time.perf_counter() - t))
    return row


def reset_all():
    for c in CASES:
        path = W / "custodian" / (c + ".json")
        if not path.exists():
            with Worker("custody-" + c) as env:
                first = env.call("reset", case=c)
                assert not first["won"] and not first["done"]
                save(path, first)
    seal(P / "reset_seal.json", {c: W / "custodian" / (c + ".json") for c in CASES})


def episode(spec):
    run, case, arm = [spec[k] for k in ("run", "case", "arm")]
    folder = W / "episodes" / run
    result = folder / "result.json"
    if result.exists():
        return read(result)
    begin = folder / "started.json"
    if not begin.exists():
        save(begin, dict(utc=now(), spec=spec))
    assert read(begin)["spec"] == spec
    base = read(W / "custodian" / (case + ".json"))
    items = events(folder)
    freezehash = filehash(P / "freeze.json")
    dialog = Dialogue(base, arm)
    steps = 0
    previous = digest(base)
    status = None
    with Worker(run) as env, ExitStack() as stack:
        cur = replay(env, case, base, items)
        if (folder / "reset.json").exists():
            save(
                folder / ("resume-" + str(time.time_ns()) + ".json"),
                dict(utc=now(), decisions=len(items)),
            )
        save(folder / "reset.json", base)
        for i, e in enumerate(items, 1):
            assert e["decision"] == i and e["previous_event"] == previous and not status
            info = dialog.prepared()[2]
            assert all(e[k] == v for k, v in info.items())
            steps += int(e["kind"] == "action")
            assert e["steps"] == steps
            status = settle(e["after"], i, steps, e["kind"])
            previous = digest(e)
            dialog.add(e)
        if status is None:
            stack.enter_context(serving(run))
        for i in range(len(items) + 1, 51):
            if status:
                break
            e = decide(
                folder,
                run,
                dialog,
                cur,
                i,
                "eval",
                case,
                steps,
                previous,
                env,
                freezehash,
            )
            items.append(e)
            cur = e["after"]
            steps = e["steps"]
            previous = digest(e)
            status = settle(cur, i, steps, e["kind"])
            dialog.add(e)
    assert status is not None
    row = dict(
        **spec,
        study="ALF3",
        status=status,
        fault=None,
        decisions=len(items),
        steps=steps,
        won=cur["won"],
        reset_sha256=digest(base),
        start_utc=read(begin)["utc"],
        end_utc=now(),
        run_seed=sample_seed("eval", case)["actual"],
        world_seed=1729,
        system_sha256=sha(system(arm).encode()),
        freeze=freezehash,
        source_hashes=[filehash(folder / (e["id"] + ".event.json")) for e in items],
    )
    save(result, row)
    return row


def main():
    hermetic()
    with exclusive():
        verify()
        assert len(read(P / "probe_seal.json")["files"]) == 16
        attest()
        reset_all()
        for s in schedule():
            update(W / "progress.json", dict(utc=now(), run=s["run"]))
            try:
                r = episode(s)
            except Exception as err:
                dest = W / "faults" / (s["run"] + "-" + str(time.time_ns()) + ".json")
                save(
                    dest,
                    dict(
                        utc=now(),
                        run=s["run"],
                        status="technical_unknown",
                        error=repr(err),
                    ),
                )
                raise
            print(r["run"], r["status"], r["decisions"], flush=True)
        seal(
            P / "main_seal.json",
            {s["run"]: W / "episodes" / s["run"] / "result.json" for s in schedule()},
        )
        assert not listeners()
        update(W / "progress.json", dict(utc=now(), stage="main_sealed"))


if __name__ == "__main__":
    {"freeze": freeze, "run": main}[sys.argv[1]]()
