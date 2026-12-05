"""Wait for a competing reservation only when the shared host proves nothing was sent."""

from decimal import Decimal
from threading import Condition
from time import monotonic, time_ns

from common import canonical
from fd9_common import FD, ROOT, P, filehash, lock, read, utc

PRE_DISPATCH = "Insufficient funds for concurrent worst-case reservations"


def snapshot(control, ident, body):
    from experiment_runtime.scheduler import current

    assert control.FD.resolve() == FD.resolve()
    records = control.rows()
    if any(r["id"] == ident for r in records) or any(
        (FD / "http" / (ident + "." + kind + ".json")).exists()
        for kind in ("request", "received", "response")
    ):
        raise control.TransportUnknown(
            "A request artifact already exists; refusal cannot be retried as unsent"
        )
    if (
        any(r["status"] in ("unsettled", "identity_mismatch") for r in records)
        or current().foreign_reservations
    ):
        raise control.TransportUnknown(
            "Unresolved external or ambiguous reservation requires reconciliation"
        )
    if any(r["status"] == "reserved" for r in records):
        return "competing"
    upper = min(1048576, len(canonical(body)) + 1024 + 32 * len(body["messages"]))
    with control.session() as session:
        funds = control.account(session)
    eligible = any(
        cur in control.TARIFF
        and available
        >= Decimal(str(control.money((0, upper, body["max_tokens"]), cur, 2)))
        for cur, available in funds.items()
    )
    return "room" if eligible else "single_unavailable"


class WaitForSettlement:
    def __init__(self, send, inspect=snapshot, audit=None):
        self.send = send
        self.inspect = inspect
        self.audit = audit
        self.condition = Condition()
        self.generation = 0
        self.halted = False

    def changed(self, *, halt=False):
        with self.condition:
            self.halted |= halt
            self.generation += 1
            self.condition.notify_all()

    def __call__(self, control, ident, kind, body, meta):
        while True:
            with self.condition:
                if self.halted:
                    raise RuntimeError("Paid admission stopped for reconciliation")
                version = self.generation
            try:
                result = self.send(control, ident, kind, body, meta)
            except RuntimeError as exc:
                if type(exc) is not RuntimeError or str(exc) != PRE_DISPATCH:
                    self.changed(halt=True)
                    raise
                try:
                    state = self.inspect(control, ident, body)
                except BaseException:
                    self.changed(halt=True)
                    raise
                start = monotonic()
                if state == "single_unavailable":
                    if self.audit:
                        self.audit(ident, state, 0)
                    self.changed(halt=True)
                    raise RuntimeError(
                        "Available authorized balance does not cover one unchanged request's full reservation"
                    ) from exc
                if state == "competing":
                    with self.condition:
                        self.condition.wait_for(
                            lambda before=version: self.generation != before, timeout=15
                        )
                if self.audit:
                    self.audit(ident, state, monotonic() - start)
                # Original sender checks the balance and its atomic reservation again, including after a wakeup.
            except BaseException:
                self.changed(halt=True)
                raise
            else:
                self.changed()
                return result


def main():
    from experiment_runtime import payment
    from fd9 import main as run

    supplement = read(P / "admission_recovery.json")
    assert filehash(P / "plan.json") == supplement["original_plan_sha256"]
    assert (
        filehash(ROOT / "scripts/fd9_admission.py")
        == supplement["admission_code_sha256"]
    )

    def audit(ident, kind, seconds):
        lock(
            FD / "system/admission-events" / f"{time_ns()}-{ident}.json",
            {
                "id": ident,
                "reason": kind,
                "seconds": round(seconds, 5),
                "utc": utc(),
                "unsent_reverified": True,
            },
        )

    payment.send_once = WaitForSettlement(payment.send_once, audit=audit)
    run()


if __name__ == "__main__":
    main()
