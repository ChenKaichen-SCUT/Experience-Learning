"""Exercise the installed held/fresh scheduler with synthetic answers and no network or GPU."""

import argparse
import asyncio
import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import LOCAL, read
from experiment_runtime.scheduler import coordinator, immutable
from parallel_experiment import activate_host


async def check(rt):
    import fd7_evaluate as ev
    from fd7_paths import initialize

    initialize()
    directory = rt.directory
    protocol = directory / "protocol"
    immutable(protocol / "asset_freeze.json", {"source": "fixture"})
    cases = [{"case": "Q1", "order": ["B", "O"]}, {"case": "Q2", "order": ["O", "B"]}]
    immutable(protocol / "sample_manifest.redacted.json", {"cases": cases})
    active = set()
    held_ids = set()
    held_peak = 0
    simultaneous_cases = 0
    first = []
    grades = []
    seen_grades = set()

    async def guard(asset, split, ident):
        return [{"guard_pass": True}]

    async def replay(boundary, workflow, asset):
        return {"batch_complete": True}

    async def held(ident, c, arm, phase, asset, allow_prior=False):
        nonlocal held_peak, simultaneous_cases
        assert (protocol / "asset_freeze.json").is_file()
        assert ident not in held_ids
        held_ids.add(ident)
        active.add((c, arm))
        held_peak = max(held_peak, len(active))
        simultaneous_cases = max(simultaneous_cases, len({k for k, _ in active}))
        await asyncio.sleep(0.01)
        active.remove((c, arm))
        return {"stage": "synthetic", "id": ident}

    async def acting(ident, c, arm, phase, asset):
        assert not (directory / "system/first_answers.json").exists()
        assert not any(k == c for k, _ in active)
        assert c not in seen_grades
        active.add((c, arm))
        first.append([c, arm])
        await asyncio.sleep(0.006)
        immutable(
            directory / "runs" / (ident + ".json"),
            {"run": ident, "arm": arm, "case": c},
        )
        active.remove((c, arm))

    async def grading(run):
        seal = read(directory / "system/first_answers.json")
        assert seal["started"] and len(seal["runs"]) == 4
        assert not active
        grades.append(run["run"])
        seen_grades.add(run["case"])
        await asyncio.sleep(0.003)

    with ExitStack() as st:
        for name, fn in {
            "reader": lambda: None,
            "deployed": lambda source, arm: {"workflow": bool(arm != "O")},
            "guard_events": guard,
            "begin": lambda c: {"case": c},
            "replay": replay,
            "trial": held,
            "fixed_dispatch": lambda ref: {"batch_complete": True},
            "observed": lambda ref: {"ordinary_visible": True},
            "run": acting,
            "scored": grading,
            "materialize": lambda: None,
        }.items():
            st.enter_context(patch.object(ev, name, fn))
        await ev.transfer()
        assert read(directory / "system/transfer_end.json")["new_gate"]
        await ev.evaluate()
        assert all(
            [a for c, a in first if c == item["case"]] == item["order"]
            for item in cases
        )
        assert (
            len(set(grades)) == 4
            and held_peak == 4
            and simultaneous_cases >= 2
            and len(held_ids) == 24
        )
        # A different private namespace exercises the closed gate, without changing the open-gate seal.
        deny = directory / "closed_gate"
        immutable(deny / "system/transfer_end.json", {"new_gate": False})
        with (
            patch.object(ev, "FD", deny),
            patch.object(
                ev, "materialize", side_effect=AssertionError("closed gate opened")
            ),
        ):
            await ev.evaluate()
        assert read(deny / "system/first_answers.json")["started"] is False
    return {
        "inputs": "synthetic scheduling fixtures",
        "held_jobs": len(held_ids),
        "held_peak": held_peak,
        "held_distinct_cases_at_once": simultaneous_cases,
        "fresh_arm_order": first,
        "scores_after_full_seal": len(grades),
        "closed_gate_starts": 0,
        "paid_requests": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    with (
        TemporaryDirectory(dir=LOCAL, prefix="gate-check-") as temp,
        coordinator(Path(temp), "fixture") as rt,
    ):
        activate_host(rt.directory)
        result = asyncio.run(check(rt))
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8", newline="\n")
