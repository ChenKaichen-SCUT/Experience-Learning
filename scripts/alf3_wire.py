"""Boundary between the official worker, ordinary dialogue, and per-run derived facts."""

from alf0_actor import FORMAT, advance
from alf3_state import Record, Turn, visible
from alf3_common import digest, initial_wire, sha


def ordinary(e):
    kind = e["kind"]
    return Turn(
        kind,
        e["command"] if kind == "action" else None,
        e["after"]["observation"]
        if kind == "action"
        else FORMAT
        if kind == "format"
        else "",
    )


class Dialogue:
    def __init__(self, reset, arm):
        self.arm = arm
        self.raw = initial_wire(reset, arm)
        self.record = Record(reset["observation"]) if arm in ("S", "ST") else None

    def prepared(self):
        wire, block = visible(self.raw, self.arm, self.record)
        info = dict(
            ordinary_prefix_sha256=digest(self.raw[1:]),
            state_sha256=sha(block.encode()) if block is not None else None,
            visible_wire_sha256=digest(wire),
            source_evidence_ids=self.record.evidence() if self.record else None,
        )
        return wire, block, info

    def add(self, e):
        self.raw = advance(self.raw, e["raw"], e["kind"], e["after"])
        if self.record is not None:
            self.record.add(ordinary(e))
