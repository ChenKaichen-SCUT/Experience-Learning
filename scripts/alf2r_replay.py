"""Independent real environment replay with no model transport."""

import time
from unittest.mock import patch
from alf0_actor import advance, parse, settle
from alf0_model import SAMPLING, generate, hermetic
from alf2r_common import (
    P,
    R,
    W,
    Worker,
    actual,
    digest,
    events,
    exclusive,
    filehash,
    initial_wire,
    now,
    read,
    save,
    sha,
)
from alf2r_run import sealed, verify_assets


def verify_turn(folder, e, wire, cur, previous, idx, ns, worker, steps):
    ident = f"d{idx:03}"
    assert e["id"] == ident and e["decision"] == idx and e["previous_event"] == previous
    assert e["before_sha256"] == digest(cur) and e["prefix_sha256"] == e[
        "visible_sha256"
    ] == digest(wire)
    assert e["system_sha256"] == sha(wire[0]["content"].encode()) and e[
        "asset_freeze_sha256"
    ] == filehash(P / "asset_freeze.json")
    expected = actual(ns, idx)
    assert e["origin"] == "model" and e["seed"] == expected
    response, m = generate(folder / "http", ident, wire, expected["actual"], 16384)
    request = read(folder / "http" / (ident + ".request.json"))
    assert request["messages"] == wire and all(
        request[k] == v for k, v in SAMPLING.items()
    )
    assert not set(request) & {"tools", "response_format", "stop"}
    assert m["usage"] == response["usage"] and m["timings"] == response["timings"]
    assert all(e[k] == m[k] for k in ("request_sha256", "response_sha256"))
    ch = response["choices"][0]
    op, cmd = parse(ch)
    assert (op, cmd) == (e["kind"], e["command"]) and e["raw"] == (
        ch["message"].get("content") or ""
    )
    assert not ch["message"].get("reasoning_content") and not m["remote_model_requests"]
    if op == "action":
        marker = read(folder / (ident + ".send.json"))
        assert marker["command"] == cmd and marker["before"] == digest(cur)
        assert (cmd in cur["admissible"]) == e["admissible_before"]
        cur = worker.call("step", command=cmd)
        steps += 1
    else:
        assert not (folder / (ident + ".send.json")).exists()
    assert cur == e["after"] and steps == e["steps"]
    return advance(wire, e["raw"], op, cur), cur, digest(e), steps


def main():
    hermetic()
    verify_assets()
    assert (P / "main_seal.json").exists()
    rows = sealed()
    out = []
    t = time.perf_counter()
    start = now()
    with (
        exclusive(),
        patch(
            "alf0_model.server_request",
            side_effect=AssertionError("offline verification"),
        ),
    ):
        for row in rows:
            case, run = row["case"], row["run"]
            folder = W / "episodes" / run
            dest = W / "verify" / (run + ".json")
            if not dest.exists():
                a = time.perf_counter()
                with Worker("replay-" + run) as env:
                    cur = env.call("reset", case=case)
                    assert (
                        cur
                        == read(folder / "reset.json")
                        == read(W / "custodian" / (case + ".json"))
                    )
                    previous = digest(cur)
                    wire = initial_wire(cur, row["arm"])
                    steps = 0
                    status = None
                    es = events(folder)
                    assert len(es) == row["decisions"] == len(row["source_hashes"])
                    for i, e in enumerate(es, 1):
                        assert (
                            status is None
                            and filehash(folder / (e["id"] + ".event.json"))
                            == row["source_hashes"][i - 1]
                        )
                        wire, cur, previous, steps = verify_turn(
                            folder,
                            e,
                            wire,
                            cur,
                            previous,
                            i,
                            row["namespace"],
                            env,
                            steps,
                        )
                        status = settle(cur, i, steps, e["kind"])
                    assert steps == row["steps"] and (
                        row["status"] == "technical_unknown"
                        or (status == row["status"] and cur["won"] == row["won"])
                    )
                    assert row["status"] == "technical_unknown" or len(
                        list((folder / "http").glob("*.dispatch.json"))
                    ) == len(es)
                    save(
                        dest,
                        dict(
                            run=run,
                            steps=steps,
                            decisions=len(es),
                            result_sha256=filehash(folder / "result.json"),
                            end_chain=previous,
                            reset_sha256=row["reset_sha256"],
                            seconds=time.perf_counter() - a,
                            utc=now(),
                            full_ordered_reply_verified=True,
                        ),
                    )
            rec = read(dest)
            assert rec["result_sha256"] == filehash(folder / "result.json")
            out.append(rec)
            if len(out) % 12 == 0:
                print("replayed", len(out), flush=True)
    if not (R / "replay_verification.json").exists():
        save(
            R / "replay_verification.json",
            dict(
                start_utc=start,
                end_utc=now(),
                wall_s=time.perf_counter() - t,
                runs=out,
                steps=sum(x["steps"] for x in out),
                decisions=sum(x["decisions"] for x in out),
                model_transports=0,
            ),
        )


if __name__ == "__main__":
    main()
