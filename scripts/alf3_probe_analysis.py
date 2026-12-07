"""Score only the 16 single-step responses, with separate prior-prefix semantics."""

from analyze_alf0 import labeled
from alf3_common import P, R, W, W2, WR, ARMS, events, filehash, jsonl, read
from alf3_object_audit import Ledger, past_numbered_commands


def main():
    assert len(read(P / "probe_seal.json")["files"]) == 16
    old = past_numbered_commands()
    mapping = read(W2 / "selected/selected.json")
    rows = []
    for p in read(P / "probe_plan.json")["prefixes"]:
        src = WR / "episodes" / p["source"]
        r = mapping[p["case"]]
        target, dest = r["path"].split("/")[0].lower().split("-")[1:4:2]
        base = read(src / "reset.json")
        labels = {}
        for a in ARMS:
            run = p["probe"] + "-" + a
            g = Ledger(base, r["kind"], (target, dest), labels, old)

            def audit(e, f):
                info = dict(
                    d=e["decision"],
                    action=labeled(e["command"], labels),
                    event_file_sha256=filehash(f / (e["id"] + ".event.json")),
                )
                return g.apply(info, e["after"], e["command"], e["kind"])

            for d in range(1, p["decision"]):
                audit(read(src / f"d{d:03}.event.json"), src)
            folder = W / "probes" / run
            e = events(folder)[0]
            row = audit(e, folder)
            direct = set(row["events"]) & {
                "target_pickup",
                "target_delivery",
                "target_treatment",
                "treated_instance_delivery",
                "official_win",
            }
            rows.append(
                dict(
                    run=run,
                    probe=p["probe"],
                    source=p["source"],
                    arm=a,
                    d=e["decision"],
                    prefix_steps=p["prior_steps"],
                    scope="one decision; subsequent task outcome unobserved",
                    seed=e["seed"],
                    system_sha256=e["system_sha256"],
                    ordinary_prefix_sha256=e["ordinary_prefix_sha256"],
                    visible_wire_sha256=e["visible_wire_sha256"],
                    state_sha256=e["state_sha256"],
                    response_sha256=e["response_sha256"],
                    request_sha256=e["request_sha256"],
                    dispatched=e["kind"] == "action",
                    accepted=e["kind"] == "action" and not row["rejected"],
                    directly_confirmed_goal_actions=sorted(direct),
                    **{k: v for k, v in row.items() if k != "d"},
                )
            )
    jsonl(R / "prefix_probes.jsonl", rows)


if __name__ == "__main__":
    main()
