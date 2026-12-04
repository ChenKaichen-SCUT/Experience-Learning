"""Atomic reservations, independent task IDs, real usage, isolated direct provider transport."""

import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from decimal import Decimal

import requests
from common import ROOT, canonical, read, sha
from fd7_paths import FD, P, digest, live, save, utc

MAX_OUTPUT = 393216
MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com"
TARIFF = {"USD": [0.003, 0.15, 0.6], "CNY": [0.02, 1, 4]}


class TransportUnknown(RuntimeError):
    pass


def payload(messages, tools=(), json_mode=False):
    body = {
        "model": MODEL,
        "thinking": {"type": "enabled"},
        "reasoning_effort": "low",
        "top_p": 0.95,
        "max_tokens": MAX_OUTPUT,
        "messages": messages,
    }
    if tools:
        body.update(tools=tools, tool_choice="auto")
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    return body


@contextmanager
def db(write=False):
    with closing(sqlite3.connect(FD / "system/ledger.sqlite", timeout=100)) as c, c:
        c.execute("PRAGMA synchronous=FULL")
        c.execute(
            "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY,value TEXT NOT NULL)"
        )
        if write:
            c.execute("BEGIN IMMEDIATE")
        yield c


def rows():
    with db() as c:
        return [
            json.loads(x)
            for (x,) in c.execute("SELECT value FROM records ORDER BY rowid")
        ]


def session():
    s = requests.Session()
    s.trust_env = False
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]+", key):
        raise ValueError("Invalid credential format")
    s.headers.update(Authorization="Bearer " + key)
    return s


def account(s):
    r = s.get(ENDPOINT + "/user/balance", allow_redirects=False, timeout=(10, 30))
    r.raise_for_status()
    data = r.json()
    if not data.get("is_available"):
        raise ValueError("Provider account unavailable")
    return {x["currency"]: Decimal(x["total_balance"]) for x in data["balance_infos"]}


def band(stamp):
    t = datetime.fromisoformat(stamp)
    return 2 if t.weekday() < 5 and (1 <= t.hour < 4 or 6 <= t.hour < 10) else 1


def money(ns, currency, multiplier):
    return float(
        sum(
            Decimal(str(rate)) * n * multiplier for n, rate in zip(ns, TARIFF[currency])
        )
        / 1000000
    )


def send_once(ident, kind, body, meta):
    live()
    if (
        not (P / "sample_manifest.redacted.json").exists()
        or not (P / "plan.json").exists()
    ):
        raise RuntimeError("Plan must precede paid requests")
    raw = canonical(body)
    out = FD / "http" / (ident + ".response.json")
    req = FD / "http" / (ident + ".request.json")
    tick = time.monotonic()
    upper = min(1048576, len(raw) + 1024 + 32 * len(body["messages"]))
    reserve = {k: money((0, upper, body["max_tokens"]), k, 2) for k in TARIFF}
    with session() as s:
        with db(True) as c:
            prev = c.execute(
                "SELECT value FROM records WHERE id=?", (ident,)
            ).fetchone()
            if prev:
                row = json.loads(prev[0])
                if row["request_sha256"] != sha(raw):
                    raise RuntimeError("Logical request changed: " + ident)
                if (
                    row["status"] == "ok"
                    and sha(out.read_bytes()) == row["response_sha256"]
                ):
                    return read(out)
                if row["status"] == "rejected" and out.exists():
                    return read(out)
                raise TransportUnknown("Unresolved paid request " + ident)
            live()
            funds = account(s)
            pending = [
                json.loads(v)
                for (v,) in c.execute(
                    "SELECT value FROM records WHERE json_extract(value,'$.status') IN ('reserved','unsettled')"
                )
            ]
            if not any(
                k in TARIFF
                and balance
                >= Decimal(str(reserve[k]))
                + sum(Decimal(str(x["reserved"][k])) for x in pending)
                for k, balance in funds.items()
            ):
                raise RuntimeError(
                    "Account funds below concurrent worst-case reservations"
                )
            row = dict(
                id=ident,
                kind=kind,
                start_utc=utc(),
                status="reserved",
                request_sha256=sha(raw),
                reserved=reserve,
                upper_input=upper,
                upper_output=body["max_tokens"],
                **meta,
            )
            req.write_bytes(raw)
            c.execute("INSERT INTO records VALUES (?,?)", (ident, json.dumps(row)))
        try:
            r = s.post(
                ENDPOINT + "/chat/completions",
                data=raw,
                headers={"Content-Type": "application/json"},
                allow_redirects=False,
                timeout=(20, None),
            )
            data = r.json()
            save(out, data)
            row.update(
                http_status=r.status_code,
                provider_request_sha256=digest(
                    r.headers.get("x-ds-trace-id") or data.get("id")
                ),
                response_sha256=sha(out.read_bytes()),
            )
            if r.status_code != 200:
                row.update(
                    status="rejected"
                    if r.status_code in (400, 401, 402, 403, 413, 422, 429)
                    else "unsettled"
                )
                return data
            u = data["usage"]
            ns = [
                u["prompt_cache_hit_tokens"],
                u["prompt_cache_miss_tokens"],
                u["completion_tokens"],
            ]
            assert sum(ns) == u["total_tokens"] and sum(ns[:2]) == u["prompt_tokens"]
            now = utc()
            a, b = band(row["start_utc"]), band(now)
            row.update(
                status="ok",
                usage=u,
                cost_usd=money(ns, "USD", a) if a == b else None,
                cost_cny=money(ns, "CNY", a) if a == b else None,
                cost_interval_usd=[
                    money(ns, "USD", min(a, b)),
                    money(ns, "USD", max(a, b)),
                ],
                model=data["model"],
                fingerprint=data.get("system_fingerprint"),
                finish=data["choices"][0]["finish_reason"],
            )
            identity_file = FD / "system/provider_identity.json"
            if (
                kind == "format"
                and ident.startswith("preflight-1")
                and not identity_file.exists()
            ):
                save(
                    identity_file,
                    {
                        "model": data["model"],
                        "fingerprint": data.get("system_fingerprint"),
                        "first_request": ident,
                    },
                )
            if (
                data["model"] != MODEL
                or data.get("system_fingerprint") != read(identity_file)["fingerprint"]
            ):
                save(FD / "system/identity_stop.json", {"id": ident, "utc": now})
                raise RuntimeError("Frozen provider identity mismatch")
            return data
        finally:
            if row["status"] == "reserved":
                row["status"] = "unsettled"
            row.update(end_utc=utc(), seconds=round(time.monotonic() - tick, 4))
            with db(True) as c:
                c.execute(
                    "UPDATE records SET value=? WHERE id=?", (json.dumps(row), ident)
                )


def call(ident, kind, body, **meta):
    # An explicit rejection and a returned but technically unusable choice are distinguishable
    # from an ambiguous transport failure. Only the former have a predefined recovery draw.
    for i in range(2):
        d = send_once(ident + ("-technical" if i else ""), kind, body, meta)
        if "choices" in d:
            choice = d["choices"][0]
            if choice["finish_reason"] not in ("length", "content_filter"):
                try:
                    for c in choice["message"].get("tool_calls") or []:
                        if not isinstance(json.loads(c["function"]["arguments"]), dict):
                            raise TypeError("Expected tool arguments object")
                    if body.get("response_format") and not isinstance(
                        json.loads(choice["message"].get("content") or ""), dict
                    ):
                        raise TypeError("Expected JSON object")
                    return d
                except (ValueError, KeyError, TypeError):
                    pass
            if choice["finish_reason"] == "content_filter":
                break
        else:
            error = str(d.get("error", {}).get("message", ""))
            # Only use an explicit remaining-context figure returned by the publisher.
            context = re.search(
                r"maximum context length is (\d+) tokens.*?(\d+) tokens in the messages",
                error,
                re.IGNORECASE | re.DOTALL,
            )
            if context and int(context[1]) > int(context[2]):
                body = {
                    **body,
                    "max_tokens": min(MAX_OUTPUT, int(context[1]) - int(context[2])),
                }
            elif "rate" not in error.lower():
                break
            time.sleep(1)
    raise TransportUnknown("Technical response " + ident)
