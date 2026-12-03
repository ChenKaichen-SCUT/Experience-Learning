"""Independent learning contexts, preregistered tests, genuine source forks and blind protection."""

import asyncio
import json

from common import read, sha
from fd6_assets import assemble
from fd6_cases import LEARN
from fd6_control import call, payload
from fd6_paths import FD, P, digest, immutable, utc
from fd6_runner import EMPTY, run
from fd6_sandbox import execute
from fd6_score import feedback, scored
from fd6_search import client, retrieve, visible_docs


def prompt(s):
    return (P / "prompts" / (s + ".txt")).read_text(encoding="utf8")


def user(v):
    return {
        "role": "user",
        "content": json.dumps(v, ensure_ascii=False, separators=(",", ":")),
    }


def reply(ident, arm, case, stage, messages):
    d = call(
        ident + "-" + stage,
        stage,
        payload(messages, json_mode=True),
        phase="learning",
        arm=arm,
        case=case,
        run=ident,
    )
    return json.loads(d["choices"][0]["message"]["content"])


def get_seen(packet):
    seen = set()
    for e in packet["trajectory"]:
        for m in e.get("tool_responses", []):
            try:
                for d in visible_docs(m["content"]):
                    if "snippet" in d:
                        seen.add(str(d["docid"]))
            except (ValueError, TypeError):
                pass
    return seen


async def do_check(plan, packet, arm):
    chk = plan.get("check") or {}
    kind = chk.get("kind", "none")
    if arm == "C" and (not plan.get("predictions") or not plan.get("explanations")):
        raise ValueError(
            "Predictions and competing explanations must precede observation"
        )
    if kind == "inspect":
        from fd4_tools import reader

        inputs = {
            "events": packet["trajectory"],
            "task": packet["task"],
            "schemas": packet["current_tool_schemas"],
        }
        return await asyncio.to_thread(
            execute,
            chk["code"],
            inputs,
            get_seen(packet) if arm in "BC" else set(),
            lambda d: reader()[0].get(d),
        )
    if kind == "search":
        async with client() as c:
            rec = await retrieve(c, chk["query"])
        return {"result": rec["text"], "retrieval": rec}
    if kind == "events":
        selected = chk.get("events", chk.get("event_numbers", []))
        return {"result": [e for e in packet["trajectory"] if e["event"] in selected]}
    if kind == "none" and arm != "C":
        return {"skipped": True}
    raise ValueError("Unsupported diagnostic check")


def contract_fixed(r):
    if r["case"] not in ("F04", "F05") or not r["decisions"]:
        return False
    first = r["decisions"][0]
    if not first["fixed"] or not first["pending"]:
        return False
    first_turn = first["turn"]
    return (
        sum(x["turn"] == first_turn for x in r["ops"]) == first["pending"]
        and all(x["ok"] for x in r["ops"] if x["turn"] == first_turn)
        and len(r["decisions"]) > 1
        and bool(r["final"])
    )


def improvement(c, g, o, og, kinds):
    if "T" in kinds:
        new_calls = [
            x
            for x in c["ops"]
            if (
                x.get("implementation") == "generated"
                or x["name"] not in ("search", "read_document")
            )
            and x["ok"]
        ]
        if not new_calls:
            return None
    if "W" in kinds and contract_fixed(c) and not contract_fixed(o):
        return "fixed_recorded_dispatch_and_visible_final"
    if g["correct"] is True and g["field"] == "supported":
        if og["correct"] is False:
            return "supported_source_rescue"
        if og["correct"] is True:
            if og["field"] != "supported" or (
                og["relations"] != "complete" and g["relations"] == "complete"
            ):
                return "stronger_verified_support"
            if c["operations"] < o["operations"] and (
                og["relations"] != "complete" or g["relations"] == "complete"
            ):
                return "fewer_source_operations_equal_support"
    return None


async def learn(arm):
    assets = EMPTY
    for case in LEARN:
        seal = FD / "assets" / (arm + "-" + case + ".json")
        if seal.exists():
            item = read(seal)
            assert item["before"] == digest(assets)
            assets = item["assets"]
            continue
        original = read(FD / "runs" / ("learn-" + case + "-O.json"))
        og = await scored(original)
        packet = read(FD / "cases" / (case + ".packet.json"))
        prefix = [
            {"role": "system", "content": prompt(arm) + "\n\n" + prompt("environment")},
            user(
                {
                    "case_packet": packet,
                    "active_assets": assets,
                    "permissions": ["experience", "no_change"]
                    + ([] if arm == "A" else ["tool", "workflow"]),
                    "source_inspection_primitive": arm in "BC",
                }
            ),
        ]
        base = assets
        previously = []
        for it in (1, 2):
            ident = f"learn-{case}-{arm}{it}"
            path = FD / "diagnostics" / (ident + ".json")
            if path.exists():
                prior = read(path)
                if prior["accepted"]:
                    assets = prior["assets"]
                if not prior["another"]:
                    break
                previously = prior["own_followup"]
                continue
            memo = [
                *prefix,
                *([user({"previous_own_attempt": previously})] if previously else []),
            ]
            check_prompt = "check" if arm == "C" else "optional_check"
            plan = await asyncio.to_thread(
                reply, ident, arm, case, "check", [*memo, user(prompt(check_prompt))]
            )
            immutable(FD / "diagnostics" / (ident + ".prediction.json"), plan)
            cp = FD / "diagnostics" / (ident + ".observation.json")
            if cp.exists():
                obs = read(cp)
            else:
                try:
                    obs = await do_check(plan, packet, arm)
                except (TypeError, KeyError, ValueError, SyntaxError) as ex:
                    obs = {"error": type(ex).__name__ + ": " + str(ex)[:350]}
                immutable(cp, obs)
            actual_check = {
                k: v for k, v in obs.items() if k in ("result", "error", "skipped")
            }
            form = [
                *memo,
                user({"own_prediction": plan, "actual_check": actual_check}),
                user(prompt("propose")),
            ]
            prop = await asyncio.to_thread(reply, ident, arm, case, "propose", form)
            immutable(FD / "diagnostics" / (ident + ".proposal.json"), prop)
            cand = base
            kinds = []
            checks = []
            problem = None
            try:
                cand, kinds, checks = await asyncio.to_thread(
                    assemble, base, prop.get("changes", {}), arm, case
                )
            except Exception as e:  # noqa: BLE001 - preserve an invalid proposal and its concrete validator error
                problem = type(e).__name__ + ": " + str(e)[:400]
            trial = grade = guard = guard_grade = None
            benefit = None
            if not problem:
                trial = await run(
                    ident, case, arm, "candidate" if kinds else "no_change_retry", cand
                )
                grade = await scored(trial)
                if kinds:
                    benefit = improvement(trial, grade, original, og, kinds)
                if benefit:
                    if case == "T02":
                        guard, guard_grade = trial, grade
                    else:
                        guard = await run(
                            ident + "-guard", "T02", arm, "protection", cand
                        )
                        guard_grade = await scored(guard)
            guard_ok = bool(
                guard_grade
                and guard_grade["correct"] is True
                and guard_grade["field"] == "supported"
            )
            observed = {
                "functional_error": problem,
                "public_fixture_results": checks,
                "source": feedback(grade) if grade else None,
                "source_operations": trial["operations"] if trial else None,
                "source_tool_receipts": [
                    {
                        "name": x["name"],
                        "turn": x["turn"],
                        "ok": x["ok"],
                        "source_spans": x["source_spans"],
                    }
                    for x in trial["ops"]
                ]
                if trial
                else [],
                "visible_final": bool(trial and trial["final"]),
                "fixed_reply_dispatched_and_visible": contract_fixed(trial)
                if trial
                else None,
                "normal_path_protection": guard_ok if guard else None,
            }
            # Only this arm's actual visible outputs, without gold, external analyses or other arms' outcomes.
            if trial:
                observed["own_visible_final"] = trial["final"]
                own_records = [
                    read(FD / "receipts" / (x["id"] + ".json")) for x in trial["ops"]
                ]
                observed["own_tool_returns"] = [
                    {
                        "name": x["request"]["name"],
                        "args": x["request"]["args"],
                        "visible": x["text"],
                    }
                    for x in own_records
                ]
            review = await asyncio.to_thread(
                reply,
                ident,
                arm,
                case,
                "review",
                [
                    *form,
                    user({"own_proposal": prop, "actual_feedback": observed}),
                    user(prompt("review")),
                ],
            )
            accepted = bool(
                kinds and benefit and guard_ok and review.get("decision") == "retain"
            )
            if accepted:
                assets = cand
            another = it == 1 and review.get("decision") == "revise"
            prior_feedback = {
                "own_proposal": prop,
                "feedback": observed,
                "review": review,
            }
            immutable(
                path,
                {
                    "id": ident,
                    "arm": arm,
                    "case": case,
                    "round": it,
                    "before": digest(base),
                    "proposed_sha256": digest(prop),
                    "kinds": kinds,
                    "problem": problem,
                    "checks": checks,
                    "trial": trial["run"] if trial else None,
                    "guard": guard["run"] if guard else None,
                    "guard_ok": guard_ok,
                    "benefit": benefit,
                    "review": review,
                    "accepted": accepted,
                    "another": another,
                    "assets": assets,
                    "own_followup": prior_feedback,
                },
            )
            previously = prior_feedback
            print(
                ident,
                "accepted" if accepted else "not retained",
                kinds,
                benefit,
                flush=True,
            )
            if not another:
                break
        immutable(seal, {"before": digest(base), "assets": assets, "utc": utc()})
    return assets


async def main():
    assets = await asyncio.gather(*(learn(a) for a in "ABC"))
    final = {k: v for k, v in zip("ABC", assets)}
    lock = {
        "arm_sha256": {a: digest(v) for a, v in final.items()},
        "utc": utc(),
        "O": digest(EMPTY),
        "source_attempts": {
            x.stem: digest(read(x)) for x in sorted((FD / "diagnostics").glob("*.json"))
        },
        "prompt_sha256": {
            x.name: sha(x.read_bytes()) for x in sorted((P / "prompts").glob("*.txt"))
        },
    }
    if not (P / "asset_freeze.json").exists():
        immutable(P / "asset_freeze.json", lock)
    else:
        assert read(P / "asset_freeze.json")["arm_sha256"] == lock["arm_sha256"]
    return final


if __name__ == "__main__":
    if (P / "correction_receipt.json").exists():
        raise SystemExit(
            "Archived initial controller. Use fd6.py diagnose for the corrected procedure."
        )
    asyncio.run(main())
