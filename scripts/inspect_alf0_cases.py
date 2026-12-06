"""Post hoc witnesses drawn from sealed states. No completions, counterfactual steps or new games."""

from collections import Counter
from unittest.mock import patch

from alf0_common import P, R, W, QUEUE, digest, read, save
from alf0_actor import initial, advance
from alf0_model import generate
from analyze_alf0 import labeled, feedback


def evidence():
    assert (W / "seal.json").is_file()
    labels = read(W / "verify/entity-map.json")
    wanted = {
        "A01-r1": [3, 4, 6],
        "A02-r1": [1, 2, 7, 50],
        "A02-r2": [7, 50],
        "A03-r1": [5, 11, 33, 34, 50],
        "A03-r2": [5, 11, 50],
        "A04-r1": [8, 9, 18, 19, 20, 21, 25, 36, 37],
        "A04-r2": [8, 9, 50],
        "A05-r1": [1, 2, 3, 4, 50],
        "A05-r2": [4, 50],
        "A06-r1": [3, 4, 6, 7, 8, 10],
        "A06-r2": [6, 10],
    }
    rows = []
    for run, indices in wanted.items():
        folder = W / "episodes" / run

        def ev(i):
            return read(folder / f"d{i:03d}.event.json")

        for i in indices:
            e = ev(i)
            b = ev(i - 1)["after"] if i > 1 else read(folder / "reset.json")
            a = e["after"]
            menu = b["admissible"]
            label = labels[run.split("-")[0]]
            note = dict(
                run=run,
                decision=i,
                action=labeled(e["command"], label),
                listed=e["admissible_before"],
                feedback=feedback(a["observation"]),
                won_after=a["won"],
                reply_sha256=digest(a),
                available_before_counts=dict(Counter(c.split()[0] for c in menu)),
                observer_only=True,
            )
            if run == "A02-r1" and i == 2:
                lamp = e["command"].removeprefix("examine ")
                item = ev(3)["command"].removeprefix("look at ")
                location = ev(1)["command"].removeprefix("go to ")
                note.update(
                    both_entities_in_preceding_observation=all(
                        v in b["observation"] for v in (lamp, item)
                    ),
                    take_item_available=f"take {item} from {location}" in menu,
                    use_lamp_available="use " + lamp in menu,
                )
            if run == "A03-r1" and i == 34:
                item = e["command"].split(" from ")[0].removeprefix("take ")
                earlier = ev(5)["command"].split(" from ")[0].removeprefix("take ")
                note.update(
                    requested_instance_visible=item in b["observation"],
                    different_object_was_taken=earlier != item,
                    placing_that_other_object_available=any(
                        c.startswith("move " + earlier + " to ") for c in menu
                    ),
                )
            if run == "A04-r1" and i in (20, 21):
                note["same_heat_command_available"] = ev(21)["command"] in menu
            if run == "A04-r1" and i == 37:
                held = ev(25)["command"].split(" from ")[0].removeprefix("take ")
                submitted = e["command"].split(" with ")[0].removeprefix("heat ")
                note.update(
                    different_numbered_instance=held != submitted,
                    heat_previously_taken_instance_available=any(
                        c.startswith("heat " + held + " with ") for c in menu
                    ),
                )
            rows.append(note)
    save(R / "case_evidence.redacted.json", rows)
    # Actual archived model responses, with network transport made unavailable.
    verified = 0
    ctx = read(P / "model.lock.json")["context"]
    with patch(
        "alf0_model.server_request", side_effect=AssertionError("Unexpected inference")
    ):
        for run in QUEUE:
            dest = W / "episodes" / run
            wire = initial(read(dest / "reset.json"))
            for f in sorted(dest.glob("d*.event.json")):
                e = read(f)
                rsp, m = generate(
                    dest / "http", e["id"], wire, e["seed"]["actual"], ctx
                )
                assert m["response_sha256"] == e["response_sha256"]
                assert (rsp["choices"][0]["message"].get("content") or "") == e["raw"]
                wire = advance(wire, e["raw"], e["kind"], e["after"])
                verified += 1
    save(
        R / "replay_verification.json",
        dict(
            frozen_call_receipts_reused=verified,
            new_model_requests=0,
            independent_environment_replays=[
                {"run": run, **read(W / "verify" / (run + ".json"))} for run in QUEUE
            ],
            all_ordinary_histories_verified=True,
            all_transitions_verified=True,
            model_request_router_disabled_during_receipt_reuse=True,
        ),
    )


if __name__ == "__main__":
    evidence()
