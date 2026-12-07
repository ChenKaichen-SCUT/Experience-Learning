"""Pure online renderer. Its inputs are one reset string and this actor's ordinary turns."""

import hashlib
import re
from dataclasses import dataclass

ID = r"[a-z][a-z0-9]* \d+"
ENTITY = re.compile(r"\b" + ID + r"\b")
START = "[CURRENT GAME RECORD]"
END = "[/CURRENT GAME RECORD]"
FORMAT = "Invalid response format. Return exactly one line: ACTION: <one environment command>, or STOP."


@dataclass(frozen=True)
class Turn:
    kind: str
    command: str | None
    feedback: str

    def __post_init__(self):
        if (
            self.kind not in ("action", "format", "stop")
            or type(self.feedback) is not str
        ):
            raise ValueError("ordinary turn expected")
        if self.kind == "action" and type(self.command) is not str:
            raise ValueError("missing ordinary command")
        if self.kind != "action" and (
            self.command is not None
            or self.feedback != (FORMAT if self.kind == "format" else "")
        ):
            raise ValueError("non-action cannot supply a world observation")


def goal_fields(reset):
    line = next(
        (s for s in reset.splitlines() if s.startswith("Your task is to: ")), None
    )
    out = dict(
        verbatim=line,
        target=None,
        quantity=None,
        treatment=None,
        destination=None,
        lamp=None,
    )
    text = line.removeprefix("Your task is to: ").removesuffix(".") if line else ""
    m = re.fullmatch(
        r"put (a|an|some|two) (?:(clean|hot|cool) )?([a-z]+) (?:in|on) ([a-z]+)", text
    )
    if m:
        out.update(
            target=m[3],
            quantity=2 if m[1] == "two" else (None if m[1] == "some" else 1),
            treatment={"hot": "heat", "clean": "clean", "cool": "cool"}.get(m[2]),
            destination=m[4],
        )
    elif m := re.fullmatch(
        r"(heat|clean|cool) (?:some|a|an) ([a-z]+) and put it (?:in|on) ([a-z]+)", text
    ):
        out.update(treatment=m[1], target=m[2], destination=m[3])
    elif m := re.fullmatch(r"find two ([a-z]+) and put them (?:in|on) ([a-z]+)", text):
        out.update(target=m[1], quantity=2, destination=m[2])
    elif m := re.fullmatch(
        r"(?:examine the ([a-z]+) with the|look at ([a-z]+) under the) ([a-z]+)", text
    ):
        out.update(target=m[1] or m[2], lamp=m[3], quantity=1)
    return out


def quoted_value(v):
    return f"{v[0]} (d{v[1]})" if v else "unknown"


class Record:
    def __init__(self, reset):
        if type(reset) is not str:
            raise TypeError("ordinary reset text required")
        self.goal = goal_fields(reset)
        self.location = (
            ("middle of the room", 0)
            if "You are in the middle of a room." in reset
            else None
        )
        self.holding = None
        self.seen = {e: 0 for e in ENTITY.findall(reset)}
        self.positions = {}
        self.treatments = {}
        self.placements = {}
        self.place_history = []
        self.lamps = {}
        self.feedback = ("reset", "initial observation", 0)
        self.sources = [hashlib.sha256(reset.encode()).hexdigest()]
        self.changes = []

    def add(self, turn):
        if type(turn) is not Turn:
            raise TypeError("only this actor's ordinary Turn is accepted")
        d = len(self.sources)
        text = turn.feedback
        self.sources.append(hashlib.sha256(text.encode()).hexdigest())
        kind = turn.kind
        if kind != "action":
            self.feedback = (
                kind,
                "format response" if kind == "format" else "actor stopped",
                d,
            )
            return
        if text.strip() == "Nothing happens.":
            self.feedback = ("refused", "Nothing happens.", d)
            return
        for entity in ENTITY.findall(text):
            self.seen[entity] = d
        tag = "unparsed"
        if m := re.match(r"You arrive at (" + ID + r")\.", text):
            self.location = (m[1], d)
            tag = "arrival"
        elif m := re.fullmatch(
            r"You pick up the (" + ID + r") from the (" + ID + r")\.", text
        ):
            obj, site = m.groups()
            self.holding = (obj, d)
            self._locate(obj, "held", d)
            tag = "pickup"
        elif m := re.fullmatch(
            r"You move the (" + ID + r") to the (" + ID + r")\.", text
        ):
            obj, site = m.groups()
            self.holding = (
                None if self.holding is None or self.holding[0] == obj else self.holding
            )
            self._locate(obj, site, d)
            self.placements[obj] = (site, d)
            self.place_history.append((obj, site, d))
            tag = "placed"
        elif m := re.fullmatch(
            r"You (clean|heat|cool) the (" + ID + r") using the (" + ID + r")\.", text
        ):
            self.treatments[m[2], m[1]] = d
            tag = "treatment"
        elif m := re.fullmatch(r"You turn (on|off) the (" + ID + r")\.", text):
            where = self.positions.get(m[2])
            self.lamps[m[2]] = (m[1], where, d)
            tag = "toggle"
        elif text.strip() == "You are not carrying anything.":
            self._inventory(None, d)
            tag = "inventory"
        elif m := re.fullmatch(
            r"You are carrying: (?:a|an|the) (" + ID + r")\.?", text.strip()
        ):
            self._inventory(m[1], d)
            tag = "inventory"
        elif text.startswith(
            (
                "You open the ",
                "You close the ",
                "You are facing ",
                "You are in the middle of a room.",
                "On the ",
                "The ",
            )
        ):
            tag = "observation"
        # Bind members only to an explicit container or the immediately described open container.
        for m in re.finditer(r"(?:On|In) the (" + ID + r"), you see ([^.]+)\.", text):
            for obj in ENTITY.findall(m[2]):
                self._locate(obj, m[1], d)
        for m in re.finditer(
            r"The (" + ID + r") is open\. In it, you see ([^.]+)\.", text
        ):
            for obj in ENTITY.findall(m[2]):
                self._locate(obj, m[1], d)
        # Long ordinary descriptions remain intact in the raw dialogue; only the first sentence is repeated.
        self.feedback = (tag, text.split(". ", 1)[0].rstrip(".") + ".", d)

    def _locate(self, obj, site, d):
        if obj in self.placements and self.placements[obj][0] != site:
            old = self.placements.pop(obj)
            self.changes.append(("placement invalidated", obj, old[1], d))
        self.positions[obj] = (site, d)

    def _inventory(self, obj, d):
        for name, (site, _) in list(self.positions.items()):
            if site == "held" and name != obj:
                self._locate(name, "unknown", d)
        self.holding = (obj or "empty", d)
        if obj:
            self._locate(obj, "held", d)

    def extract(self):
        target = self.goal["target"]
        instances = {
            k: (self.seen[k], self.positions.get(k))
            for k in sorted(self.seen)
            if k.split()[0] == target
        }
        return dict(
            goal=self.goal,
            location=self.location,
            holding=self.holding,
            targets=instances,
            treatments=[
                [obj, op, d] for (obj, op), d in sorted(self.treatments.items())
            ],
            placements=dict(sorted(self.placements.items())),
            place_history=list(self.place_history),
            lamps=dict(sorted(self.lamps.items())),
            feedback=self.feedback,
            invalidations=list(self.changes),
        )

    def render(self):
        s = self.extract()
        g = self.goal
        targets = ", ".join(
            f"{o} last mentioned d{d}; last relation {quoted_value(pos)}"
            for o, (d, pos) in s["targets"].items()
        )
        tr = ", ".join(f"{o} {op} d{d}" for o, op, d in s["treatments"])
        pl = ", ".join(f"{o} at {quoted_value(v)}" for o, v in s["placements"].items())
        lamps = ", ".join(
            f"{obj} {on} d{d}, last seen at {quoted_value(pos)}"
            for obj, (on, pos, d) in s["lamps"].items()
        )
        return "\n".join(
            [
                START,
                "Goal (verbatim): " + (g["verbatim"] or "unknown"),
                "Last confirmed location: " + quoted_value(self.location),
                "Last confirmed holding: " + quoted_value(self.holding),
                "Observed target instances: " + (targets or "none identified"),
                "Confirmed treatments (event): " + (tr or "none confirmed"),
                "Last confirmed placements still recorded: " + (pl or "none confirmed"),
                "Observed switch states: " + (lamps or "unknown"),
                f"Last feedback ({self.feedback[0]}, d{self.feedback[2]}): {self.feedback[1]}",
                "Only facts observed in this game. Unknown means unconfirmed.",
                END,
            ]
        )

    def evidence(self):
        # Exact ordinary source hashes by decision, including earlier invalidated placements.
        ds = {0, self.feedback[2]}
        for v in (self.location, self.holding):
            if v:
                ds.add(v[1])
        for d, pos in self.extract()["targets"].values():
            ds.add(d)
            if pos:
                ds.add(pos[1])
        ds.update(self.treatments.values())
        ds.update(d for _, _, d in self.place_history)
        for _, _, a, b in self.changes:
            ds.update((a, b))
        for _, pos, d in self.lamps.values():
            ds.add(d)
            if pos:
                ds.add(pos[1])
        return {str(i): self.sources[i] for i in sorted(ds)}


def state_at(reset, ordinary_events):
    record = Record(reset)
    for turn in ordinary_events:
        record.add(turn)
    return record


def visible(raw_wire, arm, record):
    if arm not in ("O", "T", "S", "ST"):
        raise ValueError(arm)
    if arm in ("O", "T"):
        return raw_wire, None
    assert raw_wire[-1]["role"] == "user"
    block = record.render()
    return [
        *raw_wire[:-1],
        dict(raw_wire[-1], content=raw_wire[-1]["content"] + "\n\n" + block),
    ], block
