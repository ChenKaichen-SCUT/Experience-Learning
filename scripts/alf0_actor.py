"""Pure one-action protocol, official win settlement and exact observation history."""

import re
from alf0_common import P

FORMAT = "Invalid response format. Return exactly one line: ACTION: <one environment command>, or STOP."
SAFE = re.compile(r"[a-zA-Z][a-zA-Z0-9 -]*")
VERBS = set(
    "look inventory examine go open close take move use clean heat cool slice help put pick".split()
)


def parse(choice):
    m = choice["message"]
    text = (m.get("content") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if m.get("tool_calls") or "\n" in text:
        return "format", None
    if text == "STOP":
        return "stop", None
    if not text.startswith("ACTION: "):
        return "format", None
    command = text[len("ACTION: ") :]
    if (
        not SAFE.fullmatch(command)
        or command.split()[0].lower() not in VERBS
        or re.search(r"\b(?:and|then)\b", command, re.I)
    ):
        return "format", None
    tail = command.partition(" ")[2]
    if re.search(
        r"\b(?:go to|take|move|put|open|close|examine|inventory|look|use|heat|cool|clean|slice)\b",
        tail,
        re.I,
    ):
        return "format", None
    return "action", command


def settle(ob, decisions, steps, kind):
    if type(ob["won"]) is not bool:
        raise ValueError("Missing official win")
    if ob["won"]:
        if not ob["done"] or ob["score"] is None or ob["score"] <= 0:
            raise ValueError("Inconsistent official win")
        return "won"
    if kind == "stop":
        return "agent_stop"
    if decisions >= 50 or steps >= 50:
        return "budget_exhausted"
    if ob["done"]:
        return "env_terminal_not_won"
    return None


def initial(ob):
    return [
        {
            "role": "system",
            "content": (P / "prompt.txt").read_text(encoding="utf8").strip(),
        },
        {"role": "user", "content": ob["observation"]},
    ]


def advance(wire, raw, kind, after):
    return [
        *wire,
        {"role": "assistant", "content": raw or ""},
        {
            "role": "user",
            "content": after["observation"] if kind == "action" else FORMAT,
        },
    ]
