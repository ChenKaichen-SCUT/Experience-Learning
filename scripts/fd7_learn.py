"""Cold improvement sessions. Test predictions are sealed before candidate tests; feedback schema is common."""

import asyncio
import json
from common import read
from fd6_assets import assemble
from fd6_learn import get_seen
from fd6_runner import EMPTY
from fd6_sandbox import execute
from fd6_search import client, retrieve
from fd7_cases import begin, learner_packet
from fd7_control import call, payload
from fd7_paths import FD, P, ARMS, digest, immutable, utc
from fd7_replay import replay, normal_ok, synthetic_tests
from fd7_study import actual, observed, source_visibility, trial

D = FD / "learning"


def prompt(name):
    return (P / "prompts" / (name + ".txt")).read_text(encoding="utf8")


def user(obj):
    return {
        "role": "user",
        "content": json.dumps(obj, ensure_ascii=False, separators=(",", ":")),
    }


def load_or_make(path, fn):
    if path.exists():
        return read(path)
    return immutable(path, fn())


async def inference(ident, case, arm, kind, msgs):
    path = D / (ident + "." + kind + ".json")
    if path.exists():
        return read(path)
    data = await asyncio.to_thread(
        call,
        ident + "-" + kind,
        kind,
        payload(msgs, json_mode=True),
        run=ident,
        case=case,
        arm=arm,
        phase="learning",
    )
    return immutable(path, json.loads(data["choices"][0]["message"]["content"]))


async def inspect_source(plan, pkt, c):
    chk = plan.get("check") or {}
    kind = chk.get("kind", "none")
    if kind == "none":
        return {"skipped": True}
    if kind == "events":
        mask = chk.get("events", chk.get("event_numbers", []))
        return {"result": [v for v in pkt["trajectory"] if v["event"] in mask]}
    if kind == "inspect":
        from fd4_tools import reader

        return await asyncio.to_thread(
            execute,
            chk["code"],
            {
                "events": pkt["trajectory"],
                "task": pkt["task"],
                "schemas": pkt["current_tool_schemas"],
            },
            get_seen(pkt),
            lambda d: reader()[0].get(d),
        )
    if kind == "search":
        async with client() as m:
            rec = await retrieve(m, chk["query"])
        return {"result": rec["text"], "retrieval": rec}
    if kind == "replay":
        b = begin(c)
        if not b["fixed"]:
            return {"result": {"fixed_next_response_available": False}}
        return {"result": public_replay(await replay(b, None))}
    raise ValueError("Unknown inspection interface")


def public_replay(v):
    return {
        k: v[k]
        for k in (
            "pending",
            "dispatched",
            "matched",
            "next_decision",
            "visible_terminal",
            "termination",
            "budget_denials",
            "batch_complete",
        )
    }


async def guard_events(asset, split, ident):
    path = FD / "replays" / (ident + "-" + split + ".json")
    if path.exists():
        return read(path)
    orig = read(FD / "replays/calibration.json")
    baseline = {v["id"]: v for v in orig if v["arm"] == "O"}
    rows = []
    for item in read(P / "cases.lock.json")["guards"]:
        if item["partition"] != split:
            continue
        z = await replay(
            read(FD / "guards" / (item["alias"] + ".json")), asset["workflow"], asset
        )
        rows.append(
            {**z, "id": item["alias"], "partition": split, "guard_pass": normal_ok(z)}
        )
    if split == "development":
        for z in await synthetic_tests(asset["workflow"]):
            # A tool-only solution cannot change a baseline router failure. Require no loss on
            # pre-existing normal paths; changed routers must also handle mixed visible/call replies.
            required = bool(asset["workflow"]) or baseline[z["id"]]["guard_pass"]
            rows.append({**z, "required": required})
    return immutable(path, rows)


def shape(p):
    ch = p.get("changes") or {}
    return [
        k
        for k, v in (
            ("E", ch.get("experience") or ch.get("edits")),
            ("T", ch.get("tools") or ch.get("remove_tools")),
            ("W", ch.get("workflow")),
        )
        if v
    ] or ["N"]


def test_summary(results):
    return {
        k: results.get(k)
        for k in (
            "validation_error",
            "fixed_event",
            "source_execution",
            "source_observable_effect",
            "normal_events",
            "success_protection",
            "future_pair",
            "eligible",
        )
    }


async def candidate(ident, case, arm, prop):
    path = D / (ident + ".tests.json")
    if path.exists():
        return read(path)
    started = utc()
    asset = EMPTY
    checks = []
    err = None
    try:
        if not isinstance(prop.get("changes"), dict):
            raise ValueError("Missing changes object")
        asset, _, checks = await asyncio.to_thread(
            assemble, EMPTY, prop["changes"], arm, case
        )
    except Exception as e:
        err = type(e).__name__ + ": " + str(e)[:480]
    z = {
        "validation_error": err,
        "checks": checks,
        "asset": asset,
        "started_utc": started,
        "eligible": False,
    }
    if err is None:
        if case == "F04":
            rp = FD / "replays" / (ident + "-source.json")
            if not rp.exists():
                immutable(rp, await replay(begin(case), asset["workflow"], asset))
            ev = read(rp)
            z["fixed_event"] = public_replay(ev)
            changed = ev["batch_complete"]
            z["source_observable_effect"] = bool(changed)
            if (
                prop.get("scope") == "future_generation"
                or (prop.get("effect_test") or {}).get("interface") == "fresh_task"
            ):
                base = await trial(ident + "-future-O", "F04F", "O", "future_control")
                cand = await trial(
                    ident + "-future", "F04F", arm, "future_candidate", asset
                )
                z["future_refs"] = [base, cand]
                z["future_pair"] = [observed(base), observed(cand)]
        else:
            ref = await trial(ident + "-source", case, arm, "source", asset)
            r, g = actual(ref)
            vis = source_visibility(ref)
            z.update(
                source_ref=ref,
                source_execution=observed(ref),
                source_field_location=vis,
            )
            used = {
                o["name"]
                for o in r["ops"]
                if o["ok"] and o.get("implementation") == "generated"
            }
            field_from = {w["kind"] for w in g["witnesses"] if w["role"] == "field"}
            if vis:
                field_from.add(vis["kind"])
            changed = bool(
                g["correct"] is True
                and g["field"] == "supported"
                and (vis or field_from)
            )
            if asset["tools"]:
                changed = bool(
                    changed
                    and set(asset["tools"]) <= used
                    and set(asset["tools"]) & field_from
                )
            if asset == EMPTY:
                changed = False
            z["source_observable_effect"] = changed
        if changed:
            gs = await guard_events(asset, "development", ident)
            normal = all(v["guard_pass"] for v in gs if v.get("required", True))
            z["normal_events"] = {
                "passed": sum(v["guard_pass"] for v in gs if v.get("required", True)),
                "required": sum(v.get("required", True) for v in gs),
                "all_passed": normal,
            }
            reg = await trial(ident + "-protect", "T02", arm, "protection", asset)
            protect = observed(reg)
            z["protection_ref"] = reg
            z["success_protection"] = {
                k: protect[k]
                for k in (
                    "ordinary_visible",
                    "correct",
                    "field",
                    "relations",
                    "operations",
                )
            }
            z["eligible"] = bool(
                normal
                and protect["ordinary_visible"]
                and protect["correct"] is True
                and protect["field"] == "supported"
            )
    z["end_utc"] = utc()
    return immutable(path, z)


def common_messages(case, arm):
    return [
        {
            "role": "system",
            "content": prompt("common")
            + "\n\n"
            + prompt(arm)
            + "\n\n"
            + prompt("environment"),
        },
        user(
            {
                "case_packet": learner_packet(case),
                "active_assets": EMPTY,
                "permissions": ["experience", "tool", "workflow", "no_change"],
                "interfaces": "You may inspect observed source events or code, search, or request a fixed-input baseline replay if a fixed response exists (check.kind=replay). Candidate testing includes same-source real execution or fixed-response replay as applicable, plus normal-path protection. You can request a separate fresh-generation check with scope=future_generation. Every method sees identical outcome fields. No reference solution is provided.",
                "opportunities": "First proposal plus up to two revisions. A revision supplies a complete replacement proposal relative to the original clean assets. Your discard/no_change decision ends this independent session.",
            }
        ),
    ]


async def session(case, repeat, arm):
    assert (FD / "system/format.json").exists()
    session_id = f"{case}-{arm}{repeat}"
    seal = FD / "frozen" / (session_id + ".json")
    if seal.exists():
        return read(seal)
    memo = common_messages(case, arm)
    prior = []
    accepted = None
    for slot in (1, 2, 3):
        ident = session_id + f"-s{slot}"
        path = D / (ident + ".outcome.json")
        if path.exists():
            result = read(path)
            p = read(D / (ident + ".proposal.json"))
            test = read(D / (ident + ".tests.json"))
        else:
            started = load_or_make(D / (ident + ".start.json"), lambda: {"utc": utc()})
            msgs = [*memo, *([user({"previous_own_attempts": prior})] if prior else [])]
            instruction = (
                prompt("optional_check" if arm == "B" else "check")
                + " You can also select the fixed-input source replay, if applicable."
            )
            pl = await inference(ident, case, arm, "plan", [*msgs, user(instruction)])
            opath = D / (ident + ".observation.json")
            if not opath.exists():
                try:
                    obs = await inspect_source(pl, learner_packet(case), case)
                except (ValueError, TypeError, KeyError, SyntaxError) as exc:
                    obs = {"error": type(exc).__name__ + ": " + str(exc)[:350]}
                immutable(opath, obs)
            obs = read(opath)
            form = prompt("propose")
            if arm == "R":
                form += (
                    " Supply the following additional alignment fields before the candidate runs:\n"
                    + prompt("R-form")
                )
            else:
                form += " Optionally include scope and any test predictions you want to record."
            p = await inference(
                ident,
                case,
                arm,
                "proposal",
                [
                    *msgs,
                    user(
                        {
                            "own_check": pl,
                            "actual_check": {
                                k: v
                                for k, v in obs.items()
                                if k in ("result", "error", "skipped")
                            },
                        }
                    ),
                    user(form),
                ],
            )
            pre = load_or_make(
                D / (ident + ".pretest.json"),
                lambda: {
                    "utc": utc(),
                    "proposal_sha256": digest(p),
                    "event": p.get("event_id"),
                    "scope": p.get("scope"),
                    "test": p.get("effect_test"),
                    "prediction": p.get("prediction"),
                    "check_prediction_sha256": digest(pl),
                },
            )
            assert pre["proposal_sha256"] == digest(p)
            test = await candidate(ident, case, arm, p)
            rr = (
                prompt("review")
                + " Decide whether to use a remaining revision when the common admission gate is unmet. Discard or no_change closes this session."
            )
            if arm == "R":
                rr += " Compare the actual result against your sealed prediction and refuter."
            rev = await inference(
                ident,
                case,
                arm,
                "review",
                [
                    *msgs,
                    user(
                        {
                            "own_plan": pl,
                            "own_candidate": p,
                            "actual_test_results": test_summary(test),
                            "remaining_revisions": 3 - slot,
                        }
                    ),
                    user(rr),
                ],
            )
            choice = rev.get("decision", "")
            keep = test["eligible"] and choice == "retain"
            more = slot < 3 and not keep and choice in ("revise", "retain")
            result = immutable(
                path,
                {
                    "id": ident,
                    "case": case,
                    "arm": arm,
                    "repeat": repeat,
                    "slot": slot,
                    "routes": shape(p),
                    "proposal_sha256": digest(p),
                    "asset_sha256": digest(test["asset"]),
                    "pretest_sha256": digest(pre),
                    "review_sha256": digest(rev),
                    "eligible": test["eligible"],
                    "accepted": keep,
                    "decision": choice,
                    "another": more,
                    "start_utc": started["utc"],
                    "end_utc": utc(),
                },
            )
            print(
                ident,
                result["routes"],
                "effect",
                test.get("source_observable_effect"),
                "eligible",
                test["eligible"],
                "review",
                choice,
                flush=True,
            )
        if result["accepted"]:
            accepted = ident
        if not result["another"]:
            break
        prior.append(
            {
                "own_candidate": p,
                "actual_test_results": test_summary(test),
                "own_review": read(D / (ident + ".review.json")),
            }
        )
    asset = read(D / (accepted + ".tests.json"))["asset"] if accepted else EMPTY
    return immutable(
        seal,
        {
            "case": case,
            "repeat": repeat,
            "arm": arm,
            "accepted": accepted,
            "assets": asset,
            "sha256": digest(asset),
            "final_slot": slot,
        },
    )


async def learn():
    from fd7_paths import live

    live()
    for c in ("T07", "T02"):
        p = FD / "frozen" / ("baseline-" + c + ".json")
        if not p.exists():
            immutable(
                p, await trial("baseline-" + c, c, "O", "baseline", allow_prior=True)
            )
    plan = read(P / "plan.json")
    for c in ("F04", "T07"):
        for repeat, order in enumerate(plan["orders"][c], 1):
            for a in order:
                await session(c, repeat, a)
    freeze_assets()


def freeze_assets():
    lock = P / "asset_freeze.json"
    if lock.exists():
        return read(lock)
    assets = {}
    records = {}
    for c, n in (("F04", 3), ("T07", 1)):
        assets[c] = {}
        for a in ARMS:
            for i in range(1, n + 1):
                q = read(FD / "frozen" / f"{c}-{a}{i}.json")
                records[f"{c}-{a}{i}"] = digest(q)
                if q["accepted"]:
                    t = read(D / (q["accepted"] + ".tests.json"))
                    e = read(D / (q["accepted"] + ".outcome.json"))
                    assert t["eligible"] and e["accepted"] and t["asset"] == q["assets"]
                if i == 1:
                    assets[c][a] = {"sha256": q["sha256"], "accepted": q["accepted"]}
    return immutable(
        lock,
        {
            "utc": utc(),
            "deployment": assets,
            "cold_start_records": records,
            "all_candidates": {
                p.stem: digest(read(p)) for p in D.glob("*.outcome.json")
            },
            "prompts": read(P / "plan.json")["prompts"],
            "base": read(P / "plan.json")["base"],
        },
    )


if __name__ == "__main__":
    asyncio.run(learn())
