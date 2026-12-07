"""Additional ordinary evidence, including objects observed at a destination before any delivery."""

import re
from collections import Counter
from alf1_metrics import command_objects, matches


class GoalEvidence:
    def __init__(self, target, destination, kind):
        self.target = target
        self.destination = destination
        self.kind = kind
        self.relations = {}
        self.target_pickups = set()
        self.target_treatments = set()
        self.confirmed = False

    def visit(self, ledger, decision, entry):
        after = decision["after"]
        s = after["observation"] if decision["kind"] == "action" else ""
        ids = command_objects(s)
        typ = entry["feedback"]
        if ids and typ == "take":
            self.relations.pop(ids[0], None)
        if len(ids) >= 2 and typ == "place":
            self.relations[ids[0]] = ids[1]
        for match in re.finditer(
            r"(?:In|On) the ([a-z]+ \d+), you see ([^.]+)\.|The ([a-z]+ \d+) is open\. In it, you see ([^.]+)\.",
            s,
        ):
            dest = match[1] or match[3]
            for obj in command_objects(match[2] or match[4]):
                self.relations[obj] = dest
        here = {
            o: loc
            for o, loc in self.relations.items()
            if matches(o, self.target) and matches(loc, self.destination)
        }
        n = max(Counter(here.values()).values(), default=0)
        wanted = {3: "clean", 4: "heat", 5: "cool"}.get(self.kind)
        if self.kind == 6:
            now = n >= 2
        elif self.kind == 2:
            now = bool(
                matches(ledger.hand(), self.target)
                and any(
                    on
                    and ledger.obsloc.get(lamp)
                    and ledger.obsloc[lamp] == ledger.location
                    and matches(lamp, self.destination)
                    for lamp, (on, _) in ledger.lamps.items()
                )
            )
        elif self.kind == 1:
            now = bool(here)
        else:
            now = any(
                (
                    (o, wanted) in ledger.treated
                    if wanted == "clean"
                    else ledger.thermal.get(o) == wanted
                )
                for o in here
            )
        changes = []
        if (
            typ == "take"
            and ids
            and matches(ids[0], self.target)
            and ids[0] not in self.target_pickups
        ):
            changes.append("first_pickup_of_instance")
            self.target_pickups.add(ids[0])
        if (
            typ == wanted
            and ids
            and matches(ids[0], self.target)
            and ids[0] not in self.target_treatments
        ):
            changes.append("first_required_treatment_of_instance")
            self.target_treatments.add(ids[0])
        if "first_delivery_of_instance" in entry["events"]:
            changes.append("first_required_destination_delivery_of_instance")
        if now and not self.confirmed:
            changes.append("complete_visible_goal_first_satisfied_or_restored")
        self.confirmed = now
        return dict(
            observed_distinct_at_destination=len(here),
            observed_max_in_same_receptacle=n,
            full_goal_from_observations=bool(now),
            new_confirmed_progress=changes,
        )
