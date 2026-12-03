"""Reconstruct what an actor could see before each decision; keep full passages and queries private."""

from collections import defaultdict

from common import read, sha
from fd2_control import FD
from fd2_http import save
from fd2_review import anonymize


def trace(case, arm):
    rid = case + "-" + arm
    run = read(FD / "runs" / (rid + ".trajectory.json"))
    events = run["events"]
    known = set()
    seen_in_arm = set()
    review = []
    tools = defaultdict(list)
    for e in events:
        if e["kind"] == "search":
            tools[e["turn"]].append(e)
    for e in events:
        if e["kind"] != "decision":
            continue
        action = {
            "turn": e["turn"],
            "actor_http": e["id"],
            "prefix_sha256": e["base_prefix_sha256"],
            "checkpoint_seen": e["checkpoint_seen"],
            "visible_before_count": len(known),
            "actions": [],
        }
        for s in tools[e["turn"]]:
            res = read(FD / "retrievals" / (s["id"] + ".json"))
            windows = []
            for rank, d in enumerate(res["docs"], 1):
                h = sha(d["snippet"].encode())
                windows.append(
                    {
                        "rank": rank,
                        "doc": anonymize(d["docid"]),
                        "window_sha256": h,
                        "score": d["score"],
                        "known_before_decision": h in known,
                        "seen_earlier_in_arm": h in seen_in_arm,
                        "snippet": d["snippet"],
                    }
                )
                seen_in_arm.add(h)
            action["actions"].append(
                {
                    "search": s["search"],
                    "receipt": s["id"],
                    "query": res["query"],
                    "query_sha256": s["query_sha256"],
                    "visible_sha256": s["visible_sha256"],
                    "windows": windows,
                }
            )
        known.update(seen_in_arm)
        review.append(action)
    final = FD / "http" / (rid + "-close.response.json")
    if final.exists():
        review.append(
            {
                "turn": "closing",
                "actor_http": rid + "-close",
                "prefix_sha256": None,
                "checkpoint_seen": False,
                "visible_before_count": len(known),
                "actions": [],
            }
        )
    return {
        "case": case,
        "arm": arm,
        "final_text": run["final_text"],
        "status": run["status"],
        "decisions": review,
    }


def private_packets():
    for p in sorted((FD / "runs").glob("*.trajectory.json")):
        case, arm = p.name.split(".")[0].split("-")
        save(FD / "arm_review" / (case + "-" + arm + ".json"), trace(case, arm))


if __name__ == "__main__":
    private_packets()
