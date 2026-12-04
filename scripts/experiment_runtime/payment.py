"""Request-level accounting shared by all roles. HTTP remains outside the reservation transaction."""

import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from decimal import Decimal

from common import canonical, read, sha

from .scheduler import current, immutable, publish_bytes


class PaidTransport:
    def __init__(self, control):
        self.control = control

    @contextmanager
    def open(self):
        with self.control.session() as connection:
            yield connection

    def balance(self, connection):
        return self.control.account(connection)

    def start(self, ident):
        return self.control.utc()

    def exchange(self, connection, ident, raw):
        r = connection.post(
            self.control.ENDPOINT + "/chat/completions",
            data=raw,
            headers={"Content-Type": "application/json"},
            allow_redirects=False,
            timeout=(20, None),
        )
        data = r.json()
        return {
            "http_status": r.status_code,
            "data": data,
            "provider_request_sha256": self.control.digest(
                r.headers.get("x-ds-trace-id") or data.get("id")
            ),
            "observed_utc": self.control.utc(),
        }


def other_reservations(directory):
    """Carry forward the outstanding count and exposure of other interrupted studies."""
    pending = []
    for dbfile in directory.parent.glob("*/system/ledger.sqlite"):
        if dbfile.parent.parent == directory:
            continue
        with closing(
            sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro", uri=True)
        ) as c:
            for (v,) in c.execute(
                "SELECT value FROM records WHERE json_extract(value,'$.status') IN ('reserved','unsettled')"
            ):
                pending.append({"reserved": json.loads(v)["reserved"]})
    return pending


def settle(control, row, raw, envelope):
    if (
        envelope["id"] != row["id"]
        or envelope["request_sha256"] != sha(raw)
        or control.digest(envelope["data"]) != envelope["data_sha256"]
    ):
        raise ValueError("Recovered provider receipt does not match the reservation")
    data = envelope["data"]
    code = envelope["http_status"]
    end = envelope["observed_utc"]
    output = control.FD / "http" / (row["id"] + ".response.json")
    immutable(output, data)
    row.update(
        http_status=code,
        response_sha256=sha(output.read_bytes()),
        provider_request_sha256=envelope["provider_request_sha256"],
        end_utc=end,
        seconds=envelope["seconds"],
    )
    if code != 200:
        row["status"] = (
            "rejected" if code in (400, 401, 402, 403, 413, 422, 429) else "unsettled"
        )
    else:
        usage = data["usage"]
        ns = [
            usage["prompt_cache_hit_tokens"],
            usage["prompt_cache_miss_tokens"],
            usage["completion_tokens"],
        ]
        if sum(ns) != usage["total_tokens"] or sum(ns[:2]) != usage["prompt_tokens"]:
            raise ValueError("Provider token usage is inconsistent")
        a, b = control.band(row["start_utc"]), control.band(end)
        row.update(
            status="ok",
            usage=usage,
            model=data["model"],
            fingerprint=data.get("system_fingerprint"),
            finish=data["choices"][0]["finish_reason"],
            cost_interval_usd=[
                control.money(ns, "USD", min(a, b)),
                control.money(ns, "USD", max(a, b)),
            ],
        )
        for currency in control.TARIFF:
            row["cost_" + currency.lower()] = (
                control.money(ns, currency, a) if a == b else None
            )
        identity = control.FD / "system/provider_identity.json"
        if (
            row["kind"] == "format"
            and row["id"].startswith("preflight-1")
            and not identity.exists()
        ):
            immutable(
                identity,
                {
                    "model": row["model"],
                    "fingerprint": row["fingerprint"],
                    "first_request": row["id"],
                },
            )
        if (
            row["model"] != control.MODEL
            or row["fingerprint"] != read(identity)["fingerprint"]
        ):
            row["status"] = "identity_mismatch"
    with control.db(True) as c:
        marker = control.FD / "system/identity_stop.json"
        if row["status"] == "identity_mismatch" and not marker.exists():
            immutable(marker, {"id": row["id"], "utc": end})
        c.execute("UPDATE records SET value=? WHERE id=?", (json.dumps(row), row["id"]))
    if row["status"] == "identity_mismatch":
        raise RuntimeError("Frozen provider identity mismatch")
    if row["status"] == "unsettled":
        raise control.TransportUnknown("Unsettled provider response " + row["id"])
    return data


def reconcile(control):
    """Finalize known replies without external I/O. Unknown delivery retains its full reserve."""
    unresolved = []
    recovered = []
    for row in control.rows():
        if row["status"] not in ("reserved", "unsettled"):
            continue
        ident = row["id"]
        receipt = control.FD / "http" / (ident + ".received.json")
        if not receipt.is_file():
            unresolved.append(ident)
            continue
        with current().request_key(ident):
            raw = (control.FD / "http" / (ident + ".request.json")).read_bytes()
            if sha(raw) != row["request_sha256"]:
                raise ValueError("Changed original request: " + ident)
            try:
                settle(control, row, raw, read(receipt))
            except control.TransportUnknown:
                unresolved.append(ident)
            else:
                recovered.append(ident)
    return {"recovered": recovered, "unresolved": unresolved}


def send_once(control, ident, kind, body, meta):
    rt = current()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", ident):
        raise ValueError("Invalid logical ID")
    raw = canonical(body)
    body_sha = sha(raw)
    request_path = control.FD / "http" / (ident + ".request.json")
    receipt_path = control.FD / "http" / (ident + ".received.json")
    provider = rt.transport or PaidTransport(control)
    with rt.request_key(ident):
        control.live()
        if not all(
            (control.P / p).is_file()
            for p in ("sample_manifest.redacted.json", "plan.json")
        ):
            raise RuntimeError("Missing frozen inputs")
        with control.db() as c:
            previous = c.execute(
                "SELECT value FROM records WHERE id=?", (ident,)
            ).fetchone()
        if previous:
            row = json.loads(previous[0])
            if (
                row["request_sha256"] != body_sha
                or row["kind"] != kind
                or row.get("scope_metadata") != meta
                or sha(request_path.read_bytes()) != body_sha
            ):
                raise ValueError("Changed logical request: " + ident)
            if row["status"] in ("ok", "rejected"):
                output = control.FD / "http" / (ident + ".response.json")
                if sha(output.read_bytes()) != row["response_sha256"]:
                    raise ValueError("Damaged settled receipt")
                return read(output)
            if receipt_path.is_file():
                return settle(control, row, raw, read(receipt_path))
            raise control.TransportUnknown("Dispatch acknowledgement unknown: " + ident)
        if (
            receipt_path.exists()
            or (control.FD / "http" / (ident + ".response.json")).exists()
        ):
            raise control.TransportUnknown(
                "Provider receipt without its reservation: " + ident
            )
        queued = time.monotonic()
        with rt.api, provider.open() as connection:
            with control.db(True) as c:
                control.live()
                if rt.foreign_reservations is None:
                    rt.foreign_reservations = other_reservations(control.FD)
                pending = [
                    json.loads(v)
                    for (v,) in c.execute(
                        "SELECT value FROM records WHERE json_extract(value,'$.status') IN ('reserved','unsettled')"
                    )
                ]
                pending.extend(rt.foreign_reservations)
                if len(pending) >= rt.api_limit:
                    raise control.TransportUnknown(
                        "Outstanding requests occupy all admission slots"
                    )
                upper = min(1048576, len(raw) + 1024 + 32 * len(body["messages"]))
                reserve = {
                    k: control.money((0, upper, body["max_tokens"]), k, 2)
                    for k in control.TARIFF
                }
                funds = provider.balance(connection)
                if not any(
                    k in reserve
                    and Decimal(str(balance))
                    >= Decimal(str(reserve[k]))
                    + sum(Decimal(str(x["reserved"][k])) for x in pending)
                    for k, balance in funds.items()
                ):
                    raise RuntimeError(
                        "Insufficient funds for concurrent worst-case reservations"
                    )
                row = dict(
                    **meta,
                    id=ident,
                    kind=kind,
                    scope_metadata=meta,
                    start_utc=provider.start(ident),
                    request_sha256=body_sha,
                    status="reserved",
                    reserved=reserve,
                    upper_input=upper,
                    upper_output=body["max_tokens"],
                )
                publish_bytes(request_path, raw)
                c.execute("INSERT INTO records VALUES (?,?)", (ident, json.dumps(row)))
            # From here on, any ambiguous failure leaves the committed reservation in place.
            with rt.track("api", ident, queued):
                receipt = provider.exchange(connection, ident, raw)
            envelope = {
                **receipt,
                "id": ident,
                "request_sha256": body_sha,
                "data_sha256": control.digest(receipt["data"]),
                "seconds": round(time.monotonic() - queued, 4),
            }
            immutable(receipt_path, envelope)
            return settle(control, row, raw, envelope)
