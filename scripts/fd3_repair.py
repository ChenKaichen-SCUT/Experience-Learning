"""Execute only a committed, evidence-selected repair plan. Keep both branches separate."""

import asyncio
import secrets
import subprocess
from decimal import Decimal as D

from common import ROOT, dump, read, sha
from fd3_control import rows
from fd3_paths import FD, P, epoch, iso, left, now, phase
from fd3_resume import BranchRun, frozen_boundary
from fd3_retrieve import client, fetch
from fd3_score import score


def start_review():
    ended = read(FD / "system/A_end.json")
    if (FD / "system/B_started.json").exists():
        return
    start = epoch(ended["utc"])
    end = min(start + 480, epoch(read(P / "plan.json")["experiment_cutoff_utc"]))
    state = {"phase": "B", "start_utc": iso(start), "end_utc": iso(end)}
    dump(FD / "system/B_started.json", state)
    dump(FD / "system/phase.json", state)


def open_c():
    plan = read(P / "repair_plan.json")
    frozen = subprocess.check_output(
        ["git", "-C", str(ROOT), "show", "HEAD:protocol/fd3/repair_plan.json"]
    )
    if sha(frozen) != sha((P / "repair_plan.json").read_bytes()):
        raise RuntimeError("Commit the repair plan before dispatch")
    if (FD / "system/C_end.json").exists():
        return plan
    if phase()["phase"] == "C":
        return plan
    if phase()["phase"] != "B" or left() <= 0:
        raise TimeoutError("Review window closed")
    # Only unused A/B time can extend the 12-minute C period; always leave 5 minutes to report.
    a = read(FD / "system/A_started.json")
    a_end = read(FD / "system/A_end.json")
    b = read(FD / "system/B_started.json")
    unused = max(0, 3300 - (epoch(a_end["utc"]) - epoch(a["start_utc"]))) + max(
        0, 480 - (now() - epoch(b["start_utc"]))
    )
    end = min(
        now() + 720 + unused, epoch(read(P / "plan.json")["experiment_cutoff_utc"])
    )
    state = {"phase": "C", "start_utc": iso(), "end_utc": iso(end)}
    dump(FD / "system/B_end.json", {"utc": state["start_utc"]})
    dump(FD / "system/phase.json", state)
    dump(FD / "system/C_started.json", state)
    return plan


def blind_queries(item):
    from common import canonical
    from fd2_retrieve import visible_docs

    case = item["case"]
    dest = FD / "review" / (case + ".query_blind.json")
    if dest.is_file():
        return
    source = read(FD / "http" / (item["decision_id"] + ".request.json"))["messages"]
    known = {
        sha(d["snippet"].encode())
        for msg in source
        if msg["role"] == "tool"
        for d in visible_docs(msg["content"])
    }
    variants = [item["original_search_id"], case + "-single-alt"]
    secrets.SystemRandom().shuffle(variants)
    key = {str(i): rid for i, rid in enumerate(variants, 1)}
    packets = {
        num: [
            {
                "rank": j,
                "text": d["snippet"],
                "old": sha(d["snippet"].encode()) in known,
                "window_sha256": sha(d["snippet"].encode()),
            }
            for j, d in enumerate(read(FD / "retrievals" / (rid + ".json"))["docs"], 1)
        ]
        for num, rid in key.items()
    }
    dump(FD / "prefixes" / (case + ".blind_key.json"), key)
    dump(
        dest,
        {
            "packets": packets,
            "mapping_commitment": sha(canonical(key)),
            "primary_fact": item["primary_fact"],
        },
    )


async def repair():
    plan = open_c()
    if (FD / "system/C_end.json").exists():
        return
    if (
        len(plan["cases"]) > 3
        or sum(c["role"] == "failure" for c in plan["cases"]) > 2
        or sum(c["role"] == "success_control" for c in plan["cases"]) > 1
    ):
        raise ValueError("Repair cap")
    deferred = []
    done = []
    reason = "frozen_plan_exhausted"
    async with client() as conn:
        for item in plan["cases"]:
            case = item["case"]
            rid = case + "-O"
            expected = read(FD / "scoring" / (rid + ".judgment.json"))["correct"]
            if expected is not (item["role"] == "success_control"):
                raise ValueError("Invalid eligible outcome")
            boundary, t, s, docs = frozen_boundary(item)
            if item.get("alternative_query_sha256"):
                alt = read(FD / "prefixes" / (case + ".alternative.json"))["query"]
                if sha(alt.encode()) != item["alternative_query_sha256"]:
                    raise ValueError("Alternative changed")
                ident = case + "-single-alt"
                if not (FD / "retrievals" / (ident + ".json")).exists():
                    await fetch(
                        conn,
                        ident,
                        alt,
                        "local_alternative",
                        case=case,
                        original_receipt=item["original_search_id"],
                    )
                blind_queries(item)
            # A two-arm forecast precedes either arm. The durable ledger additionally gates every request at peak rates.
            http = [r for r in rows("http") if r["account"] == "C"]
            exp = sum(
                (
                    D(
                        str(
                            r["known_cost_usd"]
                            if r.get("known_cost_usd") is not None
                            else r["reserved_usd"]
                        )
                    )
                    for r in http
                ),
                D(0),
            )
            complete = [
                arm
                for arm in item["order"]
                if (FD / "runs" / (case + "-" + arm + ".trajectory.json")).exists()
            ]
            n = 2 - len(complete)
            raw = read(FD / "http" / (item["decision_id"] + ".request.json"))
            from fd3_control import conservative

            _, _, worst = conservative(raw)
            # Check admission for the next actual decision and reserve a normal closing request; do not reserve hypothetical future 50-search histories.
            min_usd = max(D(".035") * n, 2 * worst + D(".01"))
            if n and (D(".30") - exp < min_usd or left() < n * 70):
                reason = "pair_admission_budget_or_time"
                break
            for arm in item["order"]:
                reminder = plan["instruction"]
                if sha(reminder.encode()) != plan["instruction_sha256"]:
                    raise ValueError("Frozen instruction changed")
                run = await BranchRun(item, arm, conn, reminder).go()
                done.append(run["rid"])
                deferred.append((case, arm))
                if run.get("fault") and "identity" in str(run["fault"]).lower():
                    reason = "provider_identity_changed"
                    break
            if reason == "provider_identity_changed":
                break
        # All available continuations are persisted before isolated grading.
        for case, arm in deferred if reason != "provider_identity_changed" else []:
            try:
                score(case, arm)
            except Exception as err:
                print("Grading unavailable", case, arm, type(err).__name__, flush=True)
    dump(FD / "system/C_end.json", {"utc": iso(), "reason": reason, "runs": done})


if __name__ == "__main__":
    asyncio.run(repair())
