"""Public-only manifest verification, local closure and optional model-free fresh replay."""

import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from alf0_common import CASES, P, QUEUE, R, ROOT, W, filehash, now, read, save

GUIDE = ROOT / "docs/alf0/ALFWORLD_ALF0_LOCAL_ENVIRONMENT_ADMISSION_GUIDE.md"


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf8").splitlines() if s]


def setup_metrics():
    target = R / "setup_metrics.json"
    if target.exists():
        return

    def birth(p):
        return getattr(p.stat(), "st_birthtime", p.stat().st_ctime)

    def interval(p):
        return round(p.stat().st_mtime - birth(p), 3) if p.is_file() else None

    archive = read(W / "install/archive-inventory.json")
    unpacked = {}
    for _, name, size, _ in archive:
        unpacked.setdefault(name, size)
    cal = [read(f) for f in (W / "system").glob("cal-*.json")]
    smoke = [read(f) for f in (W / "system").glob("smoke-model-*.json")]
    cost = read(R / "cost_summary.json")
    save(
        target,
        dict(
            method="Install boundaries from original host NTFS creation/last-write timestamps. Intervals overlap and include gaps; no GPU attribution for installation.",
            workspace_created_utc=datetime.fromtimestamp(
                birth(W), timezone.utc
            ).isoformat(),
            frozen_utc=read(P / "freeze.json")["utc"],
            setup_to_freeze_span_s=round(
                datetime.fromisoformat(read(P / "freeze.json")["utc"]).timestamp()
                - birth(W),
                3,
            ),
            dependency_build_failed_log_span_s=interval(W / "build.log"),
            completed_image_build_log_span_s=interval(W / "build-compiler.log"),
            archive_ready_utc=read(W / "install/ready.json")["utc"],
            catalog_completed_utc=datetime.fromtimestamp(
                (W / "install/catalog.json").stat().st_mtime, timezone.utc
            ).isoformat(),
            docker_image_bytes=int(
                subprocess.check_output(
                    [
                        "docker",
                        "image",
                        "inspect",
                        "--format",
                        "{{.Size}}",
                        "local/alf0-text:aaba687",
                    ],
                    text=True,
                )
            ),
            upstream_archive_bytes=sum(
                z["bytes"] for z in read(P / "data.lock.json")["archives"]
            ),
            uncompressed_archive_member_bytes=sum(unpacked.values()),
            unique_archive_files=len(unpacked),
            placement_candidate_server_seconds=sum(
                (
                    datetime.fromisoformat(x["end_utc"])
                    - datetime.fromisoformat(x["start_utc"])
                ).total_seconds()
                for x in cal
            ),
            placement_load_seconds=sum(x["load_s"] for x in cal),
            placement_http_s=cost["by_phase"]["placement"]["http_s"],
            live_smoke_http_s=cost["by_phase"]["live_smoke"]["http_s"],
            live_smoke_load_s=sum(x["load_s"] for x in smoke),
            during_setup=[
                "The upstream dockerignore excluded the build inputs; the project-specific build context includes only the required text files.",
                "Jericho's native dependency required make; build-essential and cmake were installed inside the new image.",
                "The initial container temporary filesystem rejected the official native planner library mapping; the worker uses isolated executable tmpfs with nosuid,nodev, all Linux capabilities dropped and no network. All corrections preceded formal tasks.",
            ],
            validation_games_executed=0,
        ),
    )


def public_files():
    files = set((ROOT / "docs/alf0").glob("*")) | set(P.glob("*")) | set(R.glob("*"))
    files.discard(R / "manifest.json")
    files.update(ROOT / p for p in read(P / "freeze.json")["files"])
    files.update(
        ROOT / "scripts" / n
        for n in (
            "prepare_alf0_host.py",
            "analyze_alf0.py",
            "inspect_alf0_cases.py",
            "verify_alf0_release.py",
        )
    )
    return sorted(p for p in files if p.is_file())


def privacy():
    corpus = "\n".join(f.read_text(encoding="utf8") for f in public_files()).casefold()
    private = []
    for q in QUEUE:
        p = W / "episodes" / q
        reset = read(p / "reset.json")["observation"]
        private.extend([reset, reset.split("Your task is to:")[-1].strip()])
        for f in p.glob("*.event.json"):
            e = read(f)
            cmd = e["command"] or ""
            if cmd and re.search(r"\d", cmd):
                private.append(cmd)
            feedback = e["after"]["observation"]
            if len(feedback) > 50 and re.search(r"\d", feedback):
                private.append(feedback)
    for val in set(private):
        assert val.casefold() not in corpus, "Private game content in public files"
    assert all(
        v["path"].casefold() not in corpus
        for v in read(W / "selected/selected.json").values()
    )
    assert not re.search(r"\bsk-[A-Za-z0-9]{22,}\b", corpus)
    return len(set(private))


def seal():
    from alf0_model import listeners
    from alf0_run import verify_freeze

    setup_metrics()
    verify_freeze()
    assert (W / "seal.json").is_file() and not listeners()
    containers = subprocess.check_output(
        ["docker", "ps", "-a", "--filter", "name=alf0-", "--format", "{{.Names}}"],
        text=True,
    ).strip()
    assert not containers
    rows = lines(R / "task_results.jsonl")
    cnt = Counter(x["status"] for x in rows)
    assert len(rows) == 12 and read(R / "replay_verification.json")[
        "frozen_call_receipts_reused"
    ] == sum(r["decisions"] for r in rows)
    receipts = list((W / "http").glob("*/*.meta.json")) + list(
        (W / "episodes").glob("*/http/*.meta.json")
    )
    assert len(receipts) == read(R / "cost_summary.json")["model_requests"]
    for path in receipts:
        d = read(path)
        pre = path.name.removesuffix(".meta.json")
        assert d["remote_model_requests"] == 0
        assert filehash(path.with_name(pre + ".request.json")) == d["request_sha256"]
        assert filehash(path.with_name(pre + ".response.json")) == d["response_sha256"]
    assert filehash(GUIDE) == read(P / "plan.json")["guide_sha256"]
    tests = read(R / "engineering_checks.json")
    assert tests["passed"] and len(tests["checks"]) == 10
    if not (R / "closure.json").exists():
        save(
            R / "closure.json",
            dict(
                utc=now(),
                outcomes=dict(cnt),
                completed_evaluable=12,
                technical_unknown=0,
                not_started=0,
                closure_after_independent_replay=True,
                private_seal_sha256=filehash(W / "seal.json"),
                model_receipts=len(receipts),
                owned_active_model_or_retriever_ports=[],
                owned_remaining_containers=[],
                remote_model_requests=0,
                remote_api_usd=0,
                optional_menu_diagnostic_calls=0,
                alf1_started=False,
                historical_results_modified=False,
            ),
        )
    n = privacy()
    save(
        R / "manifest.json",
        dict(
            study="ALF0",
            parent=read(P / "plan.json")["parent"],
            pre_formal_freeze_sha256=filehash(P / "freeze.json"),
            private_strings_checked=n,
            files={p.relative_to(ROOT).as_posix(): filehash(p) for p in public_files()},
        ),
    )
    public_verify()


def public_verify():
    m = read(R / "manifest.json")
    for s, h in m["files"].items():
        p = ROOT / s
        assert ".." not in Path(s).parts and p.is_file() and filehash(p) == h, s
    assert m["pre_formal_freeze_sha256"] == filehash(P / "freeze.json")
    for p, h in read(P / "freeze.json")["files"].items():
        assert filehash(ROOT / p) == h, p
    for p, h in read(P / "freeze.json")["engineering"].items():
        assert filehash(R / p) == h, p
    rows = lines(R / "task_results.jsonl")
    events = lines(R / "behavior_events.redacted.jsonl")
    pairs = lines(R / "paired_results.jsonl")
    cost = read(R / "cost_summary.json")
    runtime = read(R / "runtime_metrics.json")
    assert (
        [r["run"] for r in rows] == read(P / "sample_manifest.json")["queue"] == QUEUE
    )
    assert [p["case"] for p in pairs] == list(CASES)
    for r in rows:
        es = [e for e in events if e["run"] == r["run"]]
        assert (
            len(es) == r["decisions"] <= 50
            and sum(e["kind"] == "action" for e in es) == r["env_steps"] <= 50
        )
        assert es[-1]["won"] == r["won"] == (r["status"] == "won")
        assert sum(e["listed"] is True for e in es) == r["listed"]
        assert es[-1]["done"] and (r["status"] == "won" or len(es) == 50)
    assert dict(Counter(r["status"] for r in rows)) == runtime["status"]
    assert dict(Counter(p["group"] for p in pairs)) == runtime["grouped"]
    assert (
        len(events)
        == cost["by_phase"]["formal"]["model_requests"]
        == runtime["total"]["decisions"]
    )
    assert (
        cost["remote_model_requests"]
        == cost["remote_api_usd"]
        == cost["model_judge_calls"]
        == 0
    )
    assert read(R / "closure.json")["model_receipts"] == cost["model_requests"]
    assert all(
        e["all_responses_equal"]
        for e in read(R / "replay_verification.json")["independent_environment_replays"]
    )
    print(
        "ALF0 verified:",
        len(m["files"]),
        "public files,",
        len(rows),
        "episodes,",
        len(events),
        "decisions;",
        dict(Counter(r["status"] for r in rows)),
    )


def fresh_replay():
    from alf0_env import Worker
    from alf0_run import replay, verify_freeze

    verify_freeze()
    for run in QUEUE:
        p = W / "episodes" / run
        with Worker("readonly-" + run) as e:
            replay(
                e,
                run.split("-")[0],
                read(p / "reset.json"),
                [read(f) for f in sorted(p.glob("d*.event.json"))],
            )
    print(
        "All 12 fresh official replays matched the archived reset and transition receipts; no model generations."
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "action", choices=("setup-metrics", "seal", "verify", "fresh-replay")
    )
    {
        "setup-metrics": setup_metrics,
        "seal": seal,
        "verify": public_verify,
        "fresh-replay": fresh_replay,
    }[ap.parse_args().action]()
