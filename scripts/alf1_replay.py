"""Rebuild every confirmed transition in a fresh official worker. No model transport."""

import argparse
import time
from unittest.mock import patch

from alf0_actor import advance, initial, parse, settle
from alf0_model import SAMPLING, generate, hermetic
from alf1_common import (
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
    visible,
    run_seed,
)
from alf1_run import sealed, verify_freeze


def verify_history(res, worker=None):
    case, run = res["case"], res["run"]
    dest = W / "episodes" / run
    reset = read(dest / "reset.json")
    assert reset == read(W / "prep/resets" / (case + ".json"))
    assert (
        digest(reset) == read(P / "sample_manifest.json")["games"][case]["reset_sha256"]
    )
    if worker:
        assert worker.call("reset", case=case) == reset, (run, "reset")
    cur = reset
    wire = initial(reset)
    previous = digest(reset)
    history = events(run)
    result_hashes = res["source_hashes"]
    assert len(history) == len(result_hashes) == res["decisions"] <= 50
    source = events(res["source"]) if res["phase"] == "prefix" else []
    steps = local = forced = replayed = 0
    status = None
    for i, e in enumerate(history, 1):
        assert status is None, (run, i, "continued after terminal")
        ident = f"d{i:03}"
        assert e["id"] == ident and result_hashes[i - 1] == filehash(
            dest / (ident + ".event.json")
        )
        assert (
            e["previous_event"] == previous
            and e["prefix_sha256"] == digest(wire)
            and e["before_sha256"] == digest(cur)
        ), (run, i, "chain")
        previous = digest(e)
        req = visible(wire, cur, res["arm"])
        assert digest(req) == e["visible_sha256"]
        if res["arm"] == "Menu":
            assert req[:-1] == wire[:-1] and req[-1]["content"].endswith(
                "\n" + "\n".join(cur["admissible"])
            )
        else:
            assert req == wire
        if i <= res.get("forced_through", 0):
            se = source[i - 1]
            assert e["origin"] == (
                "forced_action" if i == res["forced_through"] else "common_prefix"
            )
            assert (
                e["source_event_sha256"] == digest(se)
                and e["seed"] is None
                and e["request_sha256"] is None
            )
            assert not (dest / "http" / (ident + ".dispatch.json")).exists()
            assert all(
                e[k] == se[k]
                for k in (
                    "raw",
                    "command",
                    "kind",
                    "prefix_sha256",
                    "after",
                    "before_sha256",
                )
            )
            forced += int(e["origin"] == "forced_action")
            replayed += int(e["origin"] == "common_prefix")
        else:
            assert e["origin"] == "model"
            expected = run_seed(res["namespace"], i)
            assert expected == e["seed"]
            rsp, meta = generate(dest / "http", ident, req, expected["actual"], 16384)
            rawreq = read(dest / "http" / (ident + ".request.json"))
            assert rawreq["messages"] == req and not (
                {"tools", "response_format", "stop"} & set(rawreq)
            )
            assert (
                meta["request_sha256"] == e["request_sha256"]
                and meta["response_sha256"] == e["response_sha256"]
            )
            assert meta["seed"] == expected["actual"] == rawreq["seed"]
            assert (
                meta["timings"] == rsp["timings"]
                and meta["usage"] == rsp["usage"]
                and not meta["remote_model_requests"]
            )
            assert all(rawreq[k] == v for k, v in SAMPLING.items())
            ch = rsp["choices"][0]
            assert parse(ch) == (e["kind"], e["command"]) and e["raw"] == (
                ch["message"].get("content") or ""
            )
            assert not ch["message"].get("reasoning_content")
            local += 1
        op = e["kind"]
        if op == "action":
            assert (e["command"] in cur["admissible"]) == e["admissible_before"]
            dispatch = read(dest / (ident + ".send.json"))
            assert dispatch["command"] == e["command"] and dispatch["before"] == digest(
                cur
            )
            if worker:
                real = worker.call("step", command=e["command"])
                assert real == e["after"], (
                    run,
                    i,
                    "official reply",
                    digest(real),
                    digest(e["after"]),
                )
            cur = e["after"]
            steps += 1
        else:
            assert e["after"] == cur and not (dest / (ident + ".send.json")).exists()
        assert steps == e["steps"] and steps <= 50
        status = settle(cur, i, steps, op)
        wire = advance(wire, e["raw"], op, cur)
    assert steps == res["steps"]
    if res["status"] != "technical_unknown":
        assert status == res["status"] and cur["won"] == res["won"]
        assert len(list((dest / "http").glob("*.dispatch.json"))) == local
    return dict(
        run=run,
        phase=res["phase"],
        status=res["status"],
        steps=steps,
        decisions=len(history),
        confirmed_cached_responses=local,
        forced_actions=forced,
        common_prefix_events=replayed,
        reset_sha256=digest(reset),
        end_chain=previous,
        real_environment=worker is not None,
        all_confirmed_observations_menus_score_done_won_agree=True,
        result_sha256=filehash(dest / "result.json"),
    )


def replay_all(fresh=False):
    hermetic()
    verify_freeze()
    rows = sealed("main_seal") + sealed("diagnostic_seal")
    public = R / "replay_verification.json"
    # A fresh recheck keeps the original release timing and never rewrites an archived row.
    records = []
    start = now()
    t = time.perf_counter()
    with (
        exclusive(),
        patch(
            "alf0_model.server_request",
            side_effect=AssertionError("model transport forbidden"),
        ),
    ):
        for n, res in enumerate(rows, 1):
            cache = W / "verify" / (res["run"] + ".json")
            if cache.exists() and not fresh:
                rec = read(cache)
                assert rec["result_sha256"] == filehash(
                    W / "episodes" / res["run"] / "result.json"
                )
            else:
                begin = time.perf_counter()
                with Worker("replay-" + res["run"]) as w:
                    rec = verify_history(res, w)
                if cache.exists():
                    old = read(cache)
                    assert all(old[k] == v for k, v in rec.items())
                    rec = old
                else:
                    rec["seconds"] = time.perf_counter() - begin
                    rec["utc"] = now()
                    save(cache, rec)
            records.append(rec)
            if n % 10 == 0:
                print("replayed", n, "/", len(rows), flush=True)
    if public.exists():
        assert read(public)["runs"] == records
    else:
        save(
            public,
            dict(
                start_utc=start,
                end_utc=now(),
                wall_s=time.perf_counter() - t,
                runs=records,
                source="fresh official Docker worker per trajectory, exact ordered menu and full returned state; confirmed model outputs reconstructed with all transport disabled",
                runs_verified=len(rows),
                steps=sum(x["steps"] for x in records),
                cached_responses=sum(x["confirmed_cached_responses"] for x in records),
                forced_actions=sum(x["forced_actions"] for x in records),
                local_generations=0,
                remote_model_requests=0,
            ),
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fresh", action="store_true")
    replay_all(cli.parse_args().fresh)
