"""Shared UTC/monotonic deadlines and durable, single-attempt FD3 accounting."""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal

from common import read
from fd3_paths import FD, phase
from fd3_paths import P as PROTO

START_WALL = time.time()
START_MONO = time.monotonic()
D = Decimal


def clock():
    return max(time.time(), START_WALL + time.monotonic() - START_MONO)


def stamp():
    return datetime.fromtimestamp(clock(), UTC).isoformat()


def epoch(s):
    return datetime.fromisoformat(s).timestamp()


def deadline(setup=False):
    plan = read(PROTO / "plan.json")
    if (FD / "system/closed.json").is_file():
        raise RuntimeError("FD3 experiment sealed")
    state = phase()
    if setup and state["phase"] != "0":
        raise RuntimeError("Preflight is closed")
    if not setup and state["phase"] not in ("0", "A", "C"):
        raise RuntimeError("No experiments in this stage")
    if not setup and not (FD / "system/ready.json").is_file():
        raise RuntimeError("Calibration required")
    return min(epoch(plan["experiment_cutoff_utc"]), epoch(state["end_utc"]))


def remaining(setup=False):
    return deadline(setup) - clock()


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
    if kind not in ("http", "search") or reservation < 0 or floor < 0:
        raise ValueError("Invalid reservation")
    if setup and (kind, fields.get("purpose")) not in (
        ("http", "model_inventory"),
        ("search", "calibration"),
    ):
        raise ValueError("Not a preflight action")
    p = read(PROTO / "plan.json")
    with transaction() as db:
        if remaining(setup) <= 0:
            raise TimeoutError("Scheduling cutoff")
        prior = [
            json.loads(v)
            for (v,) in db.execute("SELECT value FROM attempts WHERE kind=?", (kind,))
        ]
        ph = phase()["phase"]
        account = "A" if ph in ("0", "A") else "C"
        if kind == "search" and (
            ph == "0" and (fields.get("purpose") != "calibration" or len(prior) >= 3)
        ):
            raise RuntimeError("Preflight retrieval limit")
        if (
            ph == "0"
            and kind == "http"
            and fields["purpose"] not in ("format", "model_inventory")
        ):
            raise RuntimeError("No study task in preflight")
        if any(r["id"] == id for r in prior):
            raise RuntimeError("Attempt ID already spent")
        if any(r["status"] == "pending" for r in prior):
            raise RuntimeError("Another attempt pending")
        if len(prior) >= p["paid_attempts" if kind == "http" else "search_attempts"]:
            raise RuntimeError("Attempt cap")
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
        if kind == "http" and exposure + D(str(reservation)) + D(str(floor)) > D(
            str(p["budget_usd"])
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
        if kind == "http" and phase_used + D(str(reservation)) + D(str(floor)) > D(
            str(p["phase_caps"][account])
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
