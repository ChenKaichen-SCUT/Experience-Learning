"""Seal only source-validated bundles; establish the audit barrier before any held actor request."""

from common import read, sha
from fd6_paths import FD, LEARN, P, digest, immutable, save, utc
from fd6_runner import EMPTY


def final_audit():
    from fd6_control import rows

    path = P / "asset_freeze.json"
    if path.exists() and read(path).get("state") == "frozen":
        return read(path)
    if any(x.get("phase") in ("new", "transfer") for x in rows()):
        raise RuntimeError("Held actor ran before final asset audit")
    final = {}
    qualifications = []
    for a in "ABC":
        chosen = EMPTY
        previous = EMPTY
        for c in LEARN:
            sn = read(FD / "final_assets" / (a + "-" + c + ".json"))
            assert sn["before"] == digest(previous)
            pending = sn["assets"]
            if digest(pending) != digest(previous):
                tests = [
                    read(p)
                    for p in (FD / "resolved").glob("learn-" + c + "-" + a + "*.json")
                    if "." not in p.stem and read(p).get("accepted")
                ]
                assert len(tests) == 1
                t = tests[0]
                pro = read(FD / "resolved" / (t["id"] + ".proposal.json"))["changes"]
                trial = read(FD / "runs" / (t["trial"] + ".json"))
                assert (
                    t["benefit"]
                    and t["guard_ok"]
                    and t["review"]["decision"] == "retain"
                )
                evidence = {}
                for tool in pro.get("tools") or []:
                    match = []
                    for op in trial["ops"]:
                        if op["name"] == tool["name"] and op["ok"]:
                            rec = read(FD / "receipts" / (op["id"] + ".json"))
                            if rec.get("code_sha256") == digest(tool["code"]):
                                match.append(op["id"])
                    evidence[tool["name"]] = match
                changed_router = pro.get("workflow") and not pro["workflow"].get(
                    "remove"
                )
                ok = (
                    all(evidence.values())
                    and (
                        not changed_router
                        or any(x["action"] != "original" for x in trial["routes"])
                    )
                    and digest(chosen) == digest(previous)
                )
                if ok:
                    chosen = pending
                qualifications.append(
                    {
                        "case": c,
                        "arm": a,
                        "candidate": t["id"],
                        "bundle_admissible": bool(ok),
                        "tool_source_operations": evidence,
                        "guard": t["guard"],
                        "source": t["trial"],
                        "research_limit": "Combined change; a used component has no isolated marginal estimate.",
                    }
                )
            previous = pending
        immutable(FD / "final_assets" / (a + "-deployment.json"), chosen)
        final[a] = digest(chosen)
    D = FD / "resolved"
    lock = {
        "state": "frozen",
        "arm_sha256": final,
        "O": digest(EMPTY),
        "qualification": qualifications,
        "source_attempts": {x.stem: digest(read(x)) for x in sorted(D.glob("*.json"))},
        "source_runs": {
            x.stem: digest(read(x)) for x in sorted((FD / "runs").glob("*.json"))
        },
        "prompt_sha256": {
            x.name: sha(x.read_bytes()) for x in sorted((P / "prompts").glob("*.txt"))
        },
        "base": read(P / "plan.json")["base"],
        "utc": utc(),
    }
    save(path, lock)
    return lock
