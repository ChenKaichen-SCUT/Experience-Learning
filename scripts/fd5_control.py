"""Stage-local durable FD5 budget reservations; separate main and local allowances, including calibration."""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal

from common import read
from fd5_paths import FD, left
from fd5_paths import P as PROTO

START_WALL = time.time()
START_MONO = time.monotonic()
D = Decimal


def clock():
    return max(time.time(), START_WALL + time.monotonic() - START_MONO)


def stamp():
    return datetime.fromtimestamp(clock(), UTC).isoformat()


def epoch(s):
    return datetime.fromisoformat(s).timestamp()


def remaining(setup=False, account="main"):
    if not setup and not (FD / "system/ready.json").exists():
        raise RuntimeError("Calibration required")
    return (
        min(
            left(account),
            epoch(read(PROTO / "plan.json")["setup_deadline_utc"]) - clock(),
        )
        if setup
        else left(account)
    )


@contextmanager
def transaction():
    path = FD / "ledger/attempts.sqlite"
    path.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path, timeout=12)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute(
            "CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY,kind TEXT NOT NULL, value TEXT NOT NULL)"
        )
        db.execute("BEGIN IMMEDIATE")
        yield db


def rows(kind=None):
    with transaction() as db:
        data = (
            db.execute(
                "SELECT value FROM attempts WHERE kind=? ORDER BY rowid", (kind,)
            )
            if kind
            else db.execute("SELECT value FROM attempts ORDER BY rowid")
        )
        return [json.loads(v) for (v,) in data]


def reserve(id, kind, fields, reservation=0, floor=0, setup=False):
    if kind not in ("http", "search", "read", "invalid"):
        raise ValueError("Unexpected operation")
    if reservation < 0 or floor < 0:
        raise ValueError("Negative reservation")
    p = read(PROTO / "plan.json")
    arm = fields.get("arm", "")
    account = "local" if arm.startswith("L") else "main"
    authorization_path = PROTO / "financial_authorization.json"
    authorized = False
    if arm in ("L1B", "L1K", "L1C") and authorization_path.exists():
        auth = read(authorization_path)
        authorized = (
            auth["actor_case"] == fields.get("case")
            and arm in auth["states"][0]["order"]
            and clock() >= epoch(auth["frozen_utc"])
        )
    ph = "calibration" if fields["purpose"] == "calibration" else account
    with transaction() as db:
        if remaining(setup, account) <= 0:
            raise TimeoutError("FD5 scheduling cutoff")
        if (FD / "system/identity_stop.json").exists():
            raise RuntimeError("Provider identity stop")
        all_rows = [json.loads(v) for (v,) in db.execute("SELECT value FROM attempts")]
        prior = [r for r in all_rows if (r["kind"] == "http") == (kind == "http")]
        if (
            kind != "http"
            and sum(r["account"] == account for r in prior) >= p["tool_caps"][account]
        ):
            raise RuntimeError("FD5 stage tool limit")
        if any(r["id"] == id for r in prior):
            raise RuntimeError("Attempt ID already spent")
        if any(r["status"] == "pending" for r in prior):
            raise RuntimeError("Another attempt pending")
        if (
            kind == "http"
            and sum(r["account"] == account for r in prior) >= p["http_caps"][account]
        ):
            raise RuntimeError("FD5 HTTP cap")
        exposure = sum(
            (
                D(
                    str(
                        r["known_cost_usd"]
                        if r.get("known_cost_usd") is not None
                        else r.get("reserved_usd", 0)
                    )
                )
                for r in prior
            ),
            D(0),
        )
        if (
            kind == "http"
            and not authorized
            and exposure + D(str(reservation)) + D(str(floor)) > D(str(p["budget_usd"]))
        ):
            raise RuntimeError("Cost cap or closing reserve")
        phase_used = sum(
            (
                D(
                    str(
                        r["known_cost_usd"]
                        if r.get("known_cost_usd") is not None
                        else r["reserved_usd"]
                    )
                )
                for r in prior
                if r["account"] == account
            ),
            D(0),
        )
        if (
            kind == "http"
            and not authorized
            and phase_used + D(str(reservation)) + D(str(floor))
            > D(str(p["phase_caps"][account]))
        ):
            raise RuntimeError("Phase cost cap or closing reserve")
        record = {
            "phase": ph,
            "account": account,
            "prior_phase_exposure_usd": float(phase_used),
            "id": id,
            "kind": kind,
            "start_utc": stamp(),
            "status": "pending",
            "reserved_usd": float(reservation),
            "known_cost_usd": None,
            "prior_exposure_usd": float(exposure),
            "closing_reserve_usd": float(floor),
            **(
                {"financial_authorization": "protocol/fd5/financial_authorization.json"}
                if authorized
                else {}
            ),
            **fields,
        }
        db.execute("INSERT INTO attempts VALUES(?,?,?)", (id, kind, json.dumps(record)))


def settle(id, **fields):
    with transaction() as db:
        r = json.loads(
            db.execute("SELECT value FROM attempts WHERE id=?", (id,)).fetchone()[0]
        )
        if r["status"] != "pending":
            raise RuntimeError("Attempt already settled")
        r.update(fields, finished_utc=stamp())
        db.execute("UPDATE attempts SET value=? WHERE id=?", (json.dumps(r), id))


def conservative(payload):
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    bound = len(encoded) + 2048
    peak = read(PROTO / "price_snapshot.json")["peak"]
    if bound + payload.get("max_tokens", 0) > 1000000:
        raise ValueError("Context bound")
    return (
        encoded,
        bound,
        (
            D(bound) * D(str(peak["miss"]))
            + D(payload.get("max_tokens", 0)) * D(str(peak["out"]))
        )
        / D(1000000),
    )
