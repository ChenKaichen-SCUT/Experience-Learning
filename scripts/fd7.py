"""FD7 execution commands. Paid stages reject sealed state. Public verification is offline."""

import argparse
import asyncio


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "stage",
        choices="freeze replay service preflight diagnose validate transfer evaluate assess report verify seal public-verify".split(),
    )
    stage = ap.parse_args().stage
    if stage == "public-verify":
        from fd7_release import verify

        print(verify())
        return
    from fd7_paths import FD, P, R, initialize, live, read, utc, digest, immutable

    initialize()
    if stage not in ("report", "verify", "seal", "validate"):
        live()
    if stage == "freeze":
        from fd7_setup import freeze

        freeze()
    elif stage == "replay":
        from fd7_replay import start

        asyncio.run(start())
    elif stage == "service":
        from fd7_service import serve

        serve()
    elif stage == "preflight":
        from fd7_preflight import run

        run()
    elif stage == "diagnose":
        from fd7_learn import learn

        asyncio.run(learn())
    elif stage == "validate":
        from fd7_learn import freeze_assets

        print(freeze_assets()["deployment"])
    elif stage == "transfer":
        from fd7_evaluate import transfer

        asyncio.run(transfer())
    elif stage == "evaluate":
        from fd7_evaluate import evaluate

        asyncio.run(evaluate())
    elif stage == "assess":
        from fd7_review import audit

        asyncio.run(audit())
    elif stage == "report":
        from fd7_report import generate

        generate()
    elif stage == "verify":
        from fd7_verify import verify

        print(verify()["wire_and_source"])
    elif stage == "seal":
        import time
        from common import dump
        from fd7_alignment import duration
        from fd7_control import rows
        from fd7_privacy import audit

        closed = FD / "system/closed.json"
        if not closed.exists():
            c = read(R / "engineering_checks.json")
            s = read(R / "comparison_summary.json")
            tot = read(R / "cost_summary.json")["total"]
            assert (
                len(rows()) == c["wire_and_source"]["calls"] == tot["http"]
                and not tot["unresolved_worst_usd"]
            )
            assert s["transfer_rows"] == 24 and s["new"]["assigned"] == 24
            pr = audit()
            immutable(
                closed,
                {
                    "utc": utc(),
                    "paid_calls": len(rows()),
                    "receipt_checks_sha256": digest(c),
                    "asset_freeze_sha256": digest(read(P / "asset_freeze.json")),
                    "receipt_totals": tot,
                    "fd8_authorized": False,
                    "public_privacy": pr,
                },
            )
        (FD / "system/stop").touch()
        while not (FD / "system/service_end.json").exists():
            time.sleep(0.4)
        start = read(P / "plan.json")["frozen_utc"]
        end = read(FD / "system/service_end.json")["end_utc"]
        dump(
            R / "closure.json",
            {
                "sealed": True,
                "protocol_freeze_utc": start,
                "study_seal_utc": read(closed)["utc"],
                "service_end_utc": end,
                "protocol_to_service_end_seconds": duration(start, end),
                "fd8_authorized": False,
                "paid_calls": read(closed)["paid_calls"],
                "state_sha256": digest(read(closed)),
            },
        )


if __name__ == "__main__":
    main()
