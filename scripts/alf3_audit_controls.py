"""Positive and negative controls for the post hoc scorer, taken only from old sealed runs."""

from alf3_common import R, W2, WR, events, filehash, read, save
from alf3_goal_evidence import GoalEvidence
from alf3_object_audit import Ledger, past_numbered_commands
from analyze_alf0 import labeled


def audit():
    specs = {
        "C10-T": {
            8: ("rejected", True),
            9: ("tag", "target_treatment"),
            11: ("tag", "treated_instance_delivery"),
        },
        "C10-O": {12: ("tag_absent", "treated_instance_delivery")},
        "C11-T": {10: ("tag", "wrong_pickup"), 12: ("tag", "wrong_treatment")},
        "C11-O": {
            19: ("tag", "target_treatment"),
            22: ("tag", "treated_instance_delivery"),
        },
        "C24-T": {
            9: ("observed_max_in_same_receptacle", 1),
            18: ("observed_max_in_same_receptacle", 0),
            29: ("tag", "same_instance_redelivery"),
            34: ("tag", "pickup_after_delivery"),
            46: ("observed_max_in_same_receptacle", 1),
        },
        "C24-G": {25: ("observed_max_in_same_receptacle", 2)},
        "C05-T": {6: ("tag", "switch_on"), 19: ("full_goal_from_observations", True)},
        "C05-G": {22: ("full_goal_from_observations", True)},
        "C08-T": {4: ("old_unseen_rejected", True), 8: ("old_unseen_rejected", True)},
        "C06-T": {6: ("old_unseen_rejected", True)},
        "C22-T": {9: ("observed_max_in_same_receptacle", 2)},
    }
    rows = []
    old = past_numbered_commands()
    mapping = read(W2 / "selected/selected.json")
    for run, checks in specs.items():
        r = mapping[run[:3]]
        goals = r["path"].split("/")[0].lower().split("-")[1:4:2]
        f = WR / "episodes" / run
        l = {}
        ld = Ledger(read(f / "reset.json"), r["kind"], goals, l, old)
        fresh = GoalEvidence(*goals, r["kind"])
        for e in events(f):
            d = e["decision"]
            p = f / (e["id"] + ".event.json")
            meta = dict(
                d=d, action=labeled(e["command"], l), event_file_sha256=filehash(p)
            )
            z = ld.apply(meta, e["after"], e["command"], e["kind"])
            z.update(fresh.visit(ld, e, z))
            if d in checks:
                k, v = checks[d]
                valid = (
                    v in z["events"]
                    if k == "tag"
                    else v not in z["events"]
                    if k == "tag_absent"
                    else z[k] == v
                )
                assert valid, (run, d, k, v)
                rows.append(
                    dict(
                        run=run,
                        d=d,
                        field=k,
                        expected=v,
                        verified=True,
                        receipt=meta["event_file_sha256"],
                    )
                )
    save(
        R / "audit_controls.json",
        dict(
            scope="archived receipts only; independent of live S",
            assertions=rows,
            model_calls=0,
            new_env_steps=0,
        ),
    )


if __name__ == "__main__":
    audit()
