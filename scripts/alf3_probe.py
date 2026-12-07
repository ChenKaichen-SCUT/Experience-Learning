"""One locally sampled action from each fixed replayed ordinary prefix, no continuation."""

from alf0_model import hermetic, listeners
from alf0_run import replay
from alf1_common import seal
from alf3_common import (
    ARMS,
    P,
    W,
    WR,
    Worker,
    events,
    exclusive,
    read,
    save,
    filehash,
    digest,
    now,
    serving,
)
from alf3_run import decide, verify
from alf3_wire import Dialogue


def prefix(spec, arm, worker):
    folder = WR / "episodes" / spec["source"]
    base = read(folder / "reset.json")
    # Read only the prefix, even when a later source receipt exists.
    past = [read(folder / f"d{i:03}.event.json") for i in range(1, spec["decision"])]
    cur = replay(worker, spec["case"], base, past)
    dialog = Dialogue(base, arm)
    for e in past:
        dialog.add(e)
    wire, block, info = dialog.prepared()
    assert digest(cur) == spec["before_sha256"] and digest(base) == spec["reset_sha256"]
    assert info["ordinary_prefix_sha256"] == spec["ordinary_sha256"]
    assert info["state_sha256"] == (
        spec["state_sha256"] if arm in ("S", "ST") else None
    )
    return base, past, cur, dialog


def main():
    hermetic()
    with exclusive():
        verify()
        results = {}
        for s in read(P / "probe_plan.json")["prefixes"]:
            for arm in ARMS:
                pid = s["probe"]
                run = pid + "-" + arm
                folder = W / "probes" / run
                dest = folder / "result.json"
                results[run] = dest
                if dest.exists():
                    continue
                if not (folder / "started.json").exists():
                    save(folder / "started.json", dict(utc=now()))
                with Worker(run, "prefix") as env:
                    base, past, cur, dialog = prefix(s, arm, env)
                    if events(folder):
                        e = events(folder)[0]
                        assert (
                            len(events(folder)) == 1
                            and dialog.prepared()[2]["visible_wire_sha256"]
                            == e["visible_wire_sha256"]
                        )
                    else:
                        with serving(run):
                            e = decide(
                                folder,
                                run,
                                dialog,
                                cur,
                                s["decision"],
                                "probe",
                                pid,
                                s["prior_steps"],
                                digest(past[-1]),
                                env,
                                filehash(P / "freeze.json"),
                            )
                    assert e["seed"] == s["seed"]
                    save(
                        dest,
                        dict(
                            run=run,
                            case=s["case"],
                            arm=arm,
                            probe=pid,
                            start_utc=read(folder / "started.json")["utc"],
                            end_utc=now(),
                            prior_steps=s["prior_steps"],
                            prior_decisions=len(past),
                            d=e["decision"],
                            steps=int(e["kind"] == "action"),
                            event=filehash(folder / (e["id"] + ".event.json")),
                            before=digest(cur),
                            after=digest(e["after"]),
                            won=e["after"]["won"],
                        ),
                    )
                print(run, "confirmed", flush=True)
        seal(P / "probe_seal.json", results)
        assert not listeners()


if __name__ == "__main__":
    main()
