"""Prepare or run the prospective FINDER host. Historical stage executables stay sealed."""

import argparse
import asyncio
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from common import LOCAL, ROOT, read
from experiment_runtime.scheduler import (
    coordinator,
    current,
    immutable,
    ordered,
    publish_bytes,
)

PATCH = ROOT / "patches/runtime/parallel-host.patch"
STUDIES = LOCAL / "parallel_runs"


def activate_host(directory):
    """Materialize a reviewed overlay on pinned modules. All other imports remain ordinary imports."""
    patch = PATCH.read_bytes()
    files = re.findall(rb"^--- a/(fd[67]_\w+\.py)$", patch, re.MULTILINE)
    destination = directory / "host" / hashlib.sha256(patch).hexdigest()[:16]
    manifests = {
        s: read(ROOT / f"reports/fd{s}/manifest.json")["files"] for s in (6, 7)
    }
    with TemporaryDirectory(prefix="finder-host-") as folder:
        tmp = Path(folder).resolve()
        for key in files:
            name = key.decode()
            source = (ROOT / "scripts" / name).read_bytes()
            if (
                hashlib.sha256(source).hexdigest()
                != manifests[int(name[2])]["scripts/" + name]
            ):
                raise ValueError("Frozen host input changed: " + name)
            (tmp / name).write_bytes(source)
        # git apply in a non-repository temporary directory cannot touch the archived checkout.
        subprocess.run(
            ["git", "apply", "--no-index", "--whitespace=error", str(PATCH)],
            cwd=tmp,
            env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp.parent)},
            check=True,
        )
        destination.mkdir(parents=True, exist_ok=True)
        for key in files:
            name = key.decode()
            path = destination / name
            expected = (tmp / name).read_bytes()
            compile(expected, name, "exec")
            publish_bytes(path, expected)
    if any(k.decode()[:-3] in sys.modules for k in files):
        raise RuntimeError(
            "Activate the host in a fresh interpreter before importing stage modules"
        )
    sys.path.insert(0, str(destination))
    return destination


def import_inputs(bundle, directory):
    """Copy only experiment inputs. Never copy a prior run, fee record, freeze or test result."""
    fixed = (
        "plan.json",
        "sample_manifest.redacted.json",
        "sources.lock.json",
        "cases.lock.json",
    )
    files = [Path("protocol") / n for n in fixed]
    for pattern in (
        "protocol/prompts/*.txt",
        "cases/*.input.json",
        "cases/*.boundary.json",
        "cases/*.packet.json",
        "cases/selection.json",
        "guards/*.json",
        "scoring/*.gold.json",
        "reviewer/val_projection.json",
    ):
        files.extend(p.relative_to(bundle) for p in sorted(bundle.glob(pattern)))
    for name in files:
        source = bundle / name
        target = directory / name
        data = source.read_bytes()
        publish_bytes(target, data)
    plan = read(directory / "protocol/plan.json")
    prompts = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in (directory / "protocol/prompts").glob("*.txt")
    }
    if plan["prompts"] != prompts:
        raise RuntimeError("Prepared prompt files differ from the study plan")
    return {
        n.as_posix(): hashlib.sha256((directory / n).read_bytes()).hexdigest()
        for n in files
    }


async def phase(name):
    import fd7_control as control
    from experiment_runtime.payment import reconcile
    from fd7_paths import initialize, live

    initialize()
    if (control.FD / "system/ledger.sqlite").exists():
        reconciled = reconcile(control)
        if reconciled["recovered"] or reconciled["unresolved"] or name == "reconcile":
            print(
                "Recovered responses:",
                len(reconciled["recovered"]),
                "unresolved:",
                len(reconciled["unresolved"]),
            )
    if name == "reconcile":
        return
    live()
    if name == "guards":
        from fd7_replay import start

        await start()
    elif name == "preflight":
        from fd7_preflight import calibrate, provider, sandbox
        from fd7_replay import start

        await start()
        await calibrate()
        await asyncio.to_thread(sandbox)
        await asyncio.to_thread(provider)
    else:
        from fd4_tools import reader
        from fd7_evaluate import evaluate, transfer
        from fd7_learn import learn
        from fd7_review import audit

        rt = current()
        for f in ("format", "sandbox", "ready", "replay_complete"):
            if not (rt.directory / "system" / (f + ".json")).is_file():
                raise RuntimeError("Stage preflight is incomplete: " + f)
        # Warm the original tokenizer once before concurrent sessions can call the getter.
        if name == "learn":
            reader()
        if (
            name in ("transfer", "evaluate", "audit", "postfreeze")
            and not (rt.directory / "protocol/asset_freeze.json").is_file()
        ):
            raise RuntimeError("Frozen assets required")
        if name == "postfreeze":

            async def held_then_first():
                await transfer()
                await evaluate()

            async def run(fn):
                return await fn()

            await ordered((held_then_first, audit), run, 2)
            return
        await {
            "learn": learn,
            "transfer": transfer,
            "evaluate": evaluate,
            "audit": audit,
        }[name]()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "prepare",
            "guards",
            "preflight",
            "learn",
            "transfer",
            "evaluate",
            "audit",
            "postfreeze",
            "reconcile",
            "run",
        ),
    )
    parser.add_argument(
        "--study", required=True, help="isolated name under .local/parallel_runs"
    )
    parser.add_argument("--inputs", type=Path, help="input bundle for prepare")
    args = parser.parse_args()
    if args.inputs and args.action != "prepare":
        parser.error("--inputs belongs to prepare")
    with coordinator(STUDIES, args.study) as rt:
        host = activate_host(rt.directory)
        dependencies = [
            Path(__file__),
            PATCH,
            *sorted((ROOT / "scripts/experiment_runtime").glob("*.py")),
        ]
        engine = {
            "sources": {
                p.relative_to(ROOT).as_posix(): hashlib.sha256(
                    p.read_bytes()
                ).hexdigest()
                for p in dependencies
            },
            "host_modules": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(host.glob("*.py"))
            },
            "sessions": rt.sessions,
            "shared_api": rt.api_limit,
            "scalar_search_instances": 1,
            "search_batch_size": 1,
            "dispatch": "pending_tool_calls_first",
        }
        immutable(rt.directory / "system/engineering.lock.json", engine)
        if args.action == "prepare":
            from fd7_paths import initialize

            initialize()
            if args.inputs:
                hashes = import_inputs(args.inputs.resolve(), rt.directory)
                immutable(rt.directory / "inputs.lock.json", hashes)
            print("Prepared", rt.directory, "host", host.name)
        else:
            inputs = read(rt.directory / "inputs.lock.json")
            for name, expected in inputs.items():
                if (
                    hashlib.sha256((rt.directory / name).read_bytes()).hexdigest()
                    != expected
                ):
                    raise RuntimeError("Frozen input changed: " + name)
            asyncio.run(execute(args.action))


async def execute(action):
    from experiment_runtime.service import scalar_service
    from fd7_paths import FD, initialize, live

    if action in ("guards", "audit", "reconcile"):
        return await phase(action)
    initialize()
    live()
    if action == "evaluate" and not read(FD / "system/transfer_end.json")["new_gate"]:
        return await phase(action)
    async with scalar_service():
        if action == "run":
            await phase("preflight")
            await phase("learn")
            await phase("postfreeze")
        else:
            await phase(action)


if __name__ == "__main__":
    main()
