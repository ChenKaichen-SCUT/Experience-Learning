"""Validate arm-owned candidate changes; never execute generated code on the host."""

import copy
import json
import re
import sys

from common import read
from fd6_paths import FD, MANUAL, digest
from fd6_runner import experience
from fd6_sandbox import check_source, execute

sys.path.append(str(FD / "deps"))
from jsonschema import Draft7Validator

FIXTURE = {
    "fixture": "Archive entry — sample Ω.\nSecond line: lantern.\nThird line.",
    "other": "Public memo. A different entry.",
}
RESERVED = {"search"}


def retainable_text(parts, case):
    raw = json.dumps(parts, ensure_ascii=False).casefold()
    # This gate sees references only to reject leakage, never to generate instructions or supply clues.
    gold = read(FD / "scoring" / (case + ".gold.json"))["target"].strip().casefold()
    if len(gold) >= 3 and re.search(r"(?<!\w)" + re.escape(gold) + r"(?!\w)", raw):
        raise ValueError("Candidate contains a source-specific answer")
    pkt = read(FD / "cases" / (case + ".packet.json"))
    identifiers = set()
    for e in pkt["trajectory"]:
        for m in e.get("tool_responses", []):
            identifiers.update(re.findall(r'"docid"\s*:\s*"([^"]+)"', m["content"]))
    if any(
        re.search(r"(?<![\w-])" + re.escape(k.casefold()) + r"(?![\w-])", raw)
        for k in identifiers
        if len(k) >= 5
    ):
        raise ValueError("Candidate contains a source identifier")
    # Named multiword phrases or verbatim stretches of a task are instance specific.
    q = pkt["task"]
    for phrase in re.findall(r"\b[A-Z][\w'-]+(?:\s+(?:[A-Z][\w'-]+)){1,}\b", q):
        if phrase.casefold() in raw:
            raise ValueError("Task-specific expression")
    words = re.findall(r"\w+", q.casefold())
    for i in range(len(words) - 6):
        if " ".join(words[i : i + 7]) in raw:
            raise ValueError("Verbatim task fragment")
    if re.search(r"\b(?:T0[237]|F0[2345])[-_](?:O|A|B|C)\b", raw, re.IGNORECASE):
        raise ValueError("Candidate contains study case IDs")


def assemble(base, changes, arm, case):
    if not isinstance(changes, dict) or set(changes) - {
        "experience",
        "edits",
        "tools",
        "remove_tools",
        "workflow",
    }:
        raise ValueError("Unsupported asset record")
    if arm == "A" and any(
        changes.get(k) for k in ("tools", "remove_tools", "workflow")
    ):
        raise ValueError("Text-only arm")
    a = copy.deepcopy(base)
    checks = []
    kinds = []
    text = changes.get("experience") or ""
    if not isinstance(text, str):
        raise TypeError("Experience must be a string")
    if text.strip():
        retainable_text(text, case)
        a["experience"].append(text.strip())
        kinds.append("E")
    for edit in changes.get("edits") or []:
        if (
            not isinstance(edit, dict)
            or not edit.get("old")
            or not isinstance(edit.get("new"), str)
        ):
            raise ValueError("Invalid text edit")
        base_text = "" if case == "F04" else MANUAL.read_text(encoding="utf8")
        if edit["old"] not in experience(base_text, a):
            raise ValueError("Experience edit does not apply")
        retainable_text(edit["new"], case)
        a["edits"].append(edit)
        kinds.append("E")
    for name in changes.get("remove_tools") or []:
        del a["tools"][name]
        kinds.append("T")
    for t in changes.get("tools") or []:
        name = t["name"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", name) or name in RESERVED:
            raise ValueError("Invalid or reserved tool name")
        if t["parameters"].get("type") != "object":
            raise ValueError("Invalid parameter schema")
        if "$ref" in json.dumps(t["parameters"]):
            raise ValueError("External schema references unavailable")
        Draft7Validator.check_schema(t["parameters"])
        keep = {k: t[k] for k in ("name", "description", "parameters", "code")}
        retainable_text(keep, case)
        check_source(t["code"])
        args = t.get("fixture_args")
        if not isinstance(args, dict):
            raise TypeError("Missing fixture arguments")
        Draft7Validator(t["parameters"]).validate(args)
        first = execute(t["code"], args, set(FIXTURE), FIXTURE.__getitem__)
        repeat = execute(t["code"], args, set(FIXTURE), FIXTURE.__getitem__)
        if "error" in first or first.get("result") != repeat.get("result"):
            raise ValueError("Failed public fixture or non-repeatable")
        denied = execute(t["code"], args, set(), {}.get)
        assert not any(x["allowed"] for x in denied.get("accesses", []))
        checks.append(
            {
                "kind": "tool",
                "name": name,
                "fixture_return": first,
                "repeat_sha256": digest(repeat.get("result")),
                "empty_authority": denied,
                "expected": t.get("fixture_expect"),
                "code_sha256": digest(t["code"]),
            }
        )
        a["tools"][name] = keep
        kinds.append("T")
    w = changes.get("workflow")
    if w:
        if w.get("remove"):
            if not a["workflow"]:
                raise ValueError("No prior workflow")
            a["workflow"] = None
        else:
            keep = {k: w[k] for k in ("code", "purpose")}
            retainable_text(keep, case)
            check_source(keep["code"])
            for vis, fin, n, reason, allowed in [
                (True, True, 0, "stop", {"original", "finish"}),
                (False, False, 2, "tool_calls", {"dispatch", "original"}),
                (False, False, 1, "tool_calls", {"dispatch", "original"}),
                (True, False, 2, "tool_calls", {"dispatch", "original"}),
                (False, False, 0, "stop", {"original", "continue"}),
                (True, True, 0, "stop", {"original", "finish"}),
            ]:
                obs = {
                    "visible": vis,
                    "visible_final": fin,
                    "pending_calls": n,
                    "remaining_operations": 0 if len(checks) > 4 else 8,
                    "turn": 3,
                    "finish_reason": reason,
                }
                res = execute(w["code"], obs, set(), {}.get)
                if res.get("result") not in allowed:
                    raise ValueError("Normal control fixture failed")
                checks.append(
                    {
                        "kind": "routing_fixture",
                        "observation": obs,
                        "actual": res["result"],
                    }
                )
            a["workflow"] = keep
        kinds.append("W")
    return a, sorted(set(kinds)), checks
