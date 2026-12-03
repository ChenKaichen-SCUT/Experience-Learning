"""Technical recovery before held work. Reuse every existing proposal verbatim within the two slots."""

import asyncio
import json
import time

from fd6_assets import assemble
from fd6_learn import contract_fixed, do_check, improvement, prompt, reply, user
from fd6_paths import FD, LEARN, digest, immutable, read, utc
from fd6_runner import EMPTY, run
from fd6_score import feedback, scored

D = FD / "resolved"
A = FD / "final_assets"


def legacy(id, step):
    p = (
        FD
        / "diagnostics"
        / (id + "." + {"check": "prediction", "propose": "proposal"}[step] + ".json")
    )
    if p.exists():
        return read(p)
    # A response can have settled just as the maintenance barrier cancelled the waiting coroutine.
    for suffix in ("-technical", ""):
        wire = FD / "http" / (id + "-" + step + suffix + ".response.json")
        if wire.exists():
            data = read(wire)
            if "choices" in data and data["choices"][0]["finish_reason"] != "length":
                return json.loads(data["choices"][0]["message"]["content"])
    return None


async def stage_call(id, arm, case, step, messages, saved=None):
    return (
        saved
        if saved is not None
        else await asyncio.to_thread(reply, id + "-resolved", arm, case, step, messages)
    )


async def branch(id, case, arm, phase, asset):
    old = FD / "runs" / (id + ".json")
    if old.exists() and read(old)["assets_sha256"] == digest(asset):
        r = read(old)
    else:
        rid = id if not old.exists() else id + "-resolved"
        r = await run(rid, case, arm, phase, asset)
    return r, await scored(r)


async def learn_arm(arm):
    a = EMPTY
    for case in LEARN:
        seal = A / (arm + "-" + case + ".json")
        if seal.exists():
            r = read(seal)
            assert r["before"] == digest(a)
            a = r["assets"]
            continue
        base = a
        previous = []
        tested = []
        o = read(FD / "runs" / ("learn-" + case + "-O.json"))
        g0 = await scored(o)
        pkt = read(FD / "cases" / (case + ".packet.json"))
        prefix = [
            {"role": "system", "content": prompt(arm) + "\n\n" + prompt("environment")},
            user(
                {
                    "case_packet": pkt,
                    "active_assets": base,
                    "permissions": ["experience", "no_change"]
                    + ([] if arm == "A" else ["tool", "workflow"]),
                    "source_inspection_primitive": arm in "BC",
                }
            ),
        ]
        for i in (1, 2):
            id = f"learn-{case}-{arm}{i}"
            res = D / (id + ".json")
            if res.exists():
                d = read(res)
                a = d["assets"]
                previous = d["own_followup"]
                if d["trial"]:
                    tested.append(d["trial"])
                if not d["another"]:
                    break
                continue
            memo = [
                *prefix,
                *([user({"previous_own_attempt": previous})] if previous else []),
            ]
            pred0 = legacy(id, "check")
            pred = await stage_call(
                id,
                arm,
                case,
                "check",
                [*memo, user(prompt("check" if arm == "C" else "optional_check"))],
                pred0,
            )
            immutable(D / (id + ".prediction.json"), pred)
            ob_path = D / (id + ".observation.json")
            old_ob = FD / "diagnostics" / (id + ".observation.json")
            before = read(old_ob) if old_ob.exists() else {}
            if ob_path.exists():
                obs = read(ob_path)
            elif (
                before
                and "Runtime internals unavailable" not in str(before.get("error", ""))
                and pred0 is not None
            ):
                obs = immutable(ob_path, before)
            else:
                tick = time.monotonic()
                start = utc()
                try:
                    obs = await do_check(pred, pkt, arm)
                except (TypeError, KeyError, ValueError, SyntaxError, OSError) as e:
                    obs = {"error": type(e).__name__ + ": " + str(e)[:350]}
                obs.update(
                    controller_start_utc=start,
                    controller_end_utc=utc(),
                    controller_seconds=round(time.monotonic() - tick, 4),
                )
                immutable(ob_path, obs)
            observed_check = {
                k: v for k, v in obs.items() if k in ("result", "error", "skipped")
            }
            form = [
                *memo,
                user({"own_prediction": pred, "actual_check": observed_check}),
                user(prompt("propose")),
            ]
            prop0 = legacy(id, "propose")
            prop = await stage_call(id, arm, case, "propose", form, prop0)
            immutable(D / (id + ".proposal.json"), prop)
            kinds = []
            checks = []
            cand = base
            problem = None
            trial = g = guard = gg = None
            benefit = None
            try:
                cand, kinds, checks = await asyncio.to_thread(
                    assemble, base, prop.get("changes", {}), arm, case
                )
            except Exception as e:  # noqa: BLE001 - preserve the concrete error from any candidate/validator
                problem = type(e).__name__ + ": " + str(e)[:350]
            if not problem:
                trial, g = await branch(
                    id, case, arm, "candidate" if kinds else "no_change_retry", cand
                )
                tested.append(trial["run"])
                if kinds:
                    benefit = improvement(trial, g, o, g0, kinds)
                if benefit:
                    if case == "T02":
                        guard, gg = trial, g
                    else:
                        guard, gg = await branch(
                            id + "-guard", "T02", arm, "protection", cand
                        )
            ok = bool(gg and gg["correct"] is True and gg["field"] == "supported")
            observed = {
                "functional_error": problem,
                "public_fixture_results": checks,
                "source": feedback(g) if g else None,
                "visible_final": bool(trial and trial["final"]),
                "source_operations": trial["operations"] if trial else None,
                "fixed_reply_dispatched_then_visible": contract_fixed(trial)
                if trial
                else None,
                "normal_path_protection": ok if guard else None,
            }
            if trial:
                observed["own_visible_final"] = trial["final"]
                records = [
                    read(FD / "receipts" / (x["id"] + ".json")) for x in trial["ops"]
                ]
                observed["own_tool_returns"] = [
                    {
                        "name": x["request"]["name"],
                        "args": x["request"]["args"],
                        "visible": x["text"],
                    }
                    for x in records
                ]
            old = FD / "diagnostics" / (id + ".json")
            old = read(old) if old.exists() else {}
            # Reuse prior final decision when actual program, eligibility, diagnosis and feedback are unchanged.
            same = (
                old
                and pred0 is not None
                and prop0 is not None
                and old.get("before") == digest(base)
                and old.get("trial") == (trial["run"] if trial else None)
                and old.get("problem") == problem
                and old.get("benefit") == benefit
                and old.get("guard_ok") == ok
                and old.get("kinds") == kinds
                and obs == before
            )
            review = (
                old["review"]
                if same
                else await stage_call(
                    id,
                    arm,
                    case,
                    "review",
                    [
                        *form,
                        user({"own_proposal": prop, "actual_feedback": observed}),
                        user(prompt("review")),
                    ],
                )
            )
            accepted = bool(
                kinds and benefit and ok and review.get("decision") == "retain"
            )
            if accepted:
                a = cand
            another = (
                i == 1
                and not accepted
                and (
                    review.get("decision") == "revise"
                    or legacy(f"learn-{case}-{arm}2", "propose") is not None
                )
            )
            previous = {"own_proposal": prop, "feedback": observed, "review": review}
            immutable(
                res,
                {
                    "id": id,
                    "case": case,
                    "arm": arm,
                    "round": i,
                    "before": digest(base),
                    "assets": a,
                    "proposed_sha256": digest(prop),
                    "kinds": kinds,
                    "problem": problem,
                    "trial": trial["run"] if trial else None,
                    "guard": guard["run"] if guard else None,
                    "benefit": benefit,
                    "guard_ok": ok,
                    "checks": checks,
                    "review": review,
                    "another": another,
                    "accepted": accepted,
                    "own_followup": previous,
                    "reused_original_prediction": pred0 is not None,
                    "reused_original_proposal": prop0 is not None,
                    "reused_original_review": bool(same),
                    "earlier_asset_snapshot_differed": bool(
                        prop0 is not None and digest(base) != digest(EMPTY)
                    ),
                },
            )
            print(
                id,
                "retained" if accepted else "not retained",
                kinds,
                benefit,
                flush=True,
            )
            if not another:
                break
        deployment = None
        if not tested:
            r, g = await branch(
                "learn-" + case + "-" + arm + "-unchanged",
                case,
                arm,
                "unchanged_after_rejection",
                base,
            )
            deployment = r["run"]
        immutable(
            seal,
            {
                "before": digest(base),
                "assets": a,
                "utc": utc(),
                "source_runs": tested,
                "unmodified_if_all_invalid": deployment,
            },
        )
    return a


async def resolved_learning():
    D.mkdir(exist_ok=True)
    A.mkdir(exist_ok=True)
    for c in LEARN:
        await scored(read(FD / "runs" / ("learn-" + c + "-O.json")))
    for arm in "PH":
        await scored(read(FD / "runs" / ("reference-T07-" + arm + ".json")))
    assets = await asyncio.gather(*(learn_arm(a) for a in "ABC"))
    from fd6_freeze import final_audit

    final_audit()
    return assets
