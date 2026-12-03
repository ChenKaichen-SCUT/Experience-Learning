"""Record all pre-repair charged work, preserve a zero-dispatch interruption and reopen admission."""

from common import read, sha
from fd6_admission import resume
from fd6_control import rows
from fd6_paths import FD, P, digest, immutable, utc


def apply():
    m = FD / "system/controller_correction.json"
    if not m.exists():
        return
    if (P / "correction_receipt.json").exists():
        resume()
        return
    rr = rows()
    assert not any(r["status"] in ("reserved", "unsettled") for r in rr)
    assert not any(r.get("phase") in ("transfer", "new") for r in rr)
    keeper = FD / "system/interrupted_runs"
    keeper.mkdir(exist_ok=True)
    interrupted = []
    for p in (FD / "runs").glob("learn-*.json"):
        run = read(p)
        if (
            run["fault"] == "actor_transport_or_protocol"
            and run["end_utc"] >= read(m)["utc"]
        ):
            assert not (
                FD
                / "http"
                / (
                    run["run"]
                    + f"-d{run['prior_turns'] + run['turns']:02d}.response.json"
                )
            ).exists()
            dest = keeper / p.name
            if dest.exists():
                raise RuntimeError("Existing private interruption")
            p.rename(dest)
            interrupted.append(
                {
                    "run": run["run"],
                    "sha256": sha(dest.read_bytes()),
                    "completed_decisions": len(run["decisions"]),
                    "operations": len(run["ops"]),
                    "start_utc": run["start_utc"],
                    "interrupted_utc": run["end_utc"],
                }
            )
    files = {
        x.name: sha(x.read_bytes()) for x in sorted((FD / "diagnostics").glob("*.json"))
    }
    immutable(
        P / "correction_receipt.json",
        {
            "utc": utc(),
            "maintenance": read(m),
            "settled_calls": len(rr),
            "unsettled": 0,
            "held_calls": 0,
            "initial_attempt_files": files,
            "http_rows_sha256": digest(rr),
            "interrupted": interrupted,
        },
    )
    resume()


if __name__ == "__main__":
    apply()
