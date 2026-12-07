"""Independent, post-seal object audit. Does not import the online state parser."""

import re
from collections import Counter
from alf1_metrics import command_objects, matches
from analyze_alf0 import feedback, labeled
from alf3_common import W1, A, read, filehash, sha


def past_numbered_commands():
    out = {}
    for r in read(A / "history.lock.json")["refs"]:
        path = W1 / "episodes" / r["run"] / f"d{r['d']:03}.event.json"
        assert filehash(path) == r["file"]
        cmd = read(path)["command"]
        if command_objects(cmd):
            out.setdefault(cmd, []).append((r["run"], r["d"]))
    return out


def alias(obj, labels):
    if obj is None:
        return None
    return labeled("use " + obj, labels)[4:]


class Ledger:
    def __init__(self, base, kind, goal, labels, old):
        self.kind = kind
        self.target, self.dest = goal
        self.labels = labels
        self.old = old
        self.visible = set(command_objects(base["observation"]))
        self.goal_mentions = set(x for x in self.visible if matches(x, self.target))
        self.held = None
        self.place = {}
        self.arrived = set()
        self.location = (
            "middle of the room"
            if "You are in the middle of a room." in base["observation"]
            else None
        )
        self.obsloc = {}
        self.treated = {}
        self.thermal = {}
        self.ever_delivered = set()
        self.deliveries = []
        self.lamps = {}
        self.ever_placed = {}
        self.exact = []
        self.history = []
        self.last_provenance = {}

    def hand(self):
        return self.held if self.held not in (None, "empty") else None

    def confirmed_goal(self):
        here = {
            obj: loc
            for obj, loc in self.place.items()
            if matches(obj, self.target) and matches(loc, self.dest)
        }
        if self.kind == 1:
            return bool(here)
        if self.kind == 2:
            return bool(
                matches(self.hand(), self.target)
                and any(
                    on and pos and pos == self.location and matches(lamp, self.dest)
                    for lamp, (on, pos) in self.lamps.items()
                )
            )
        if self.kind == 6:
            return max(Counter(here.values()).values(), default=0) >= 2
        treatment = {3: "clean", 4: "heat", 5: "cool"}[self.kind]
        return any(
            (
                (obj, treatment) in self.treated
                if self.kind == 3
                else self.thermal.get(obj) == treatment
            )
            for obj in here
        )

    def apply(self, e, after, cmd, kind):
        d = e["d"]
        obs = after["observation"]
        sent = kind == "action"
        typ = feedback(obs) if sent else kind
        actors = command_objects(cmd)
        named = command_objects(obs) if sent else []
        rejected = sent and typ == "nothing_happens"
        overlap = sent and cmd in self.old
        missing = sorted(set(actors) - self.visible)
        if overlap:
            self.exact.append(
                dict(
                    d=d,
                    old_source=self.old[cmd],
                    unseen=len(missing),
                    rejected=rejected,
                )
            )
        obj = named[0] if named else None
        site = named[1] if len(named) > 1 else None
        target = matches(obj, self.target)
        destination = matches(site, self.dest)
        beforehand = self.hand()
        beforeloc = self.location
        events = []
        appeared = sorted(
            o for o in set(named) - self.visible if matches(o, self.target)
        )
        if typ == "arrive" and obj:
            self.location = obj
            if obj not in self.arrived:
                events.append("new_location")
            self.arrived.add(obj)
        if typ == "take" and obj and site:
            if (
                obj in self.place
                and self.place[obj] == site
                and target
                and matches(site, self.dest)
            ):
                events.append("pickup_after_delivery")
            self.held = obj
            self.place.pop(obj, None)
            events.append("target_pickup" if target else "wrong_pickup")
        elif typ == "place" and obj and site:
            self.held = None
            self.place[obj] = site
            self.ever_placed[obj] = site
            if target and destination:
                self.deliveries.append((obj, site))
                events.append("target_delivery")
                if obj in self.ever_delivered:
                    events.append("same_instance_redelivery")
                else:
                    events.append("first_delivery_of_instance")
                self.ever_delivered.add(obj)
                wanted = {3: "clean", 4: "heat", 5: "cool"}.get(self.kind)
                if wanted is not None and (
                    (obj, wanted) in self.treated
                    if wanted == "clean"
                    else self.thermal.get(obj) == wanted
                ):
                    events.append("treated_instance_delivery")
            else:
                events.append("wrong_destination" if target else "wrong_delivery")
        elif typ in ("cool", "heat", "clean") and obj:
            self.treated[obj, typ] = d
            if typ in ("heat", "cool"):
                self.thermal[obj] = typ
            if not target:
                events.append("wrong_treatment")
            elif {3: "clean", 4: "heat", 5: "cool"}.get(self.kind) == typ:
                events.append("target_treatment")
            else:
                events.append("other_treatment_of_target")
        elif typ == "toggle" and obj:
            direction = re.match(r"You turn (on|off) the ", obs)
            if direction:
                self.lamps[obj] = (direction[1] == "on", self.obsloc.get(obj))
                events.append("switch_" + direction[1])
        elif sent and obs.strip() == "You are not carrying anything.":
            self.held = "empty"
        elif sent and obs.startswith("You are carrying:") and len(named) == 1:
            self.held = named[0]
        # Ordinary source only. The container after a successful open also provides an explicit listing.
        if sent:
            for pat in (
                r"(?:On|In) the ([a-z]+\s+\d+), you see ([^.]+)",
                r"The ([a-z]+\s+\d+) is open\. In it, you see ([^.]+)",
            ):
                for holder, contents in re.findall(pat, obs):
                    for item in command_objects(contents):
                        self.obsloc[item] = holder
                        if item in self.place and self.place[item] != holder:
                            self.place.pop(item)
        self.visible.update(named)
        self.goal_mentions.update(o for o in named if matches(o, self.target))
        if appeared:
            events.append("new_target_mentioned")
        a = lambda v: alias(v, self.labels)
        goal_now = self.confirmed_goal()
        if goal_now:
            events.append("ordinary_goal_satisfied")
        if after["won"]:
            events.append("official_win")
        here = {
            o: loc
            for o, loc in self.place.items()
            if matches(o, self.target) and matches(loc, self.dest)
        }
        obj_event = typ in ("take", "place", "clean", "cool", "heat", "toggle")
        row = dict(
            d=d,
            action=e["action"],
            feedback=typ,
            events=events,
            confirmed_obj=a(obj) if obj_event else None,
            confirmed_with=a(site) if obj_event else None,
            holder_before=a(beforehand),
            holder_after=a(self.hand()),
            held_target_after=matches(self.hand(), self.target),
            location_before=a(beforeloc),
            location_after=a(self.location),
            exact_old_numbered=bool(overlap),
            unseen_old_operands=len(missing) if overlap else 0,
            old_unseen_rejected=bool(overlap and missing and rejected),
            uses_only_previously_observed_operands=(not missing) if actors else None,
            current_distinct_at_destination=len(here),
            max_same_receptacle=max(Counter(here.values()).values(), default=0),
            distinct_ever_delivered=len(self.ever_delivered),
            cumulative_deliveries=len(self.deliveries),
            rejected=rejected,
            fresh_target_count=len(appeared),
            official_won=after["won"],
            receipt=e["event_file_sha256"],
        )
        self.history.append(row)
        return row

    def check_online(self, record, src_observations, decision):
        """Check each concrete claim, prior observation sources, and missing supported facts separately."""
        fields = record["fields"]
        sources = record["sources"]
        errors = []
        n = 0

        def check(name, yes):
            nonlocal n
            n += 1
            if not yes:
                errors.append(name)

        check(
            "goal_sentence",
            fields["goal"]["verbatim"] is not None
            and fields["goal"]["verbatim"] in src_observations[0],
        )
        if fields["goal"]["target"]:
            check("goal_type", fields["goal"]["target"] == self.target)
        if fields["goal"]["destination"]:
            check("goal_destination", fields["goal"]["destination"] == self.dest)
        if fields["goal"]["lamp"]:
            check("goal_lamp", fields["goal"]["lamp"] == self.dest)
        if fields["goal"]["treatment"]:
            check(
                "goal_treatment",
                fields["goal"]["treatment"]
                == {3: "clean", 4: "heat", 5: "cool"}.get(self.kind),
            )
        if fields["goal"]["quantity"]:
            check(
                "goal_quantity",
                fields["goal"]["quantity"] == (2 if self.kind == 6 else 1),
            )
        missing = []
        if fields["holding"]:
            check("holding", fields["holding"][0] == self.held)
        if fields["location"]:
            check("location", fields["location"][0] == self.location)
        for name, (seen, relation) in fields["targets"].items():
            check(
                "target_identity",
                matches(name, self.target)
                and name in command_objects(src_observations[seen]),
            )
            if relation:
                label, idx = relation
                src = src_observations[idx]
                check(
                    "target_relation",
                    name in command_objects(src)
                    and (
                        label in command_objects(src)
                        or label in ("held", "unknown")
                        or label == "empty"
                    )
                    if label != "unknown"
                    else True,
                )
        if set(fields["targets"]) != self.goal_mentions:
            missing.append("mentioned_target")
        for obj, op, d in fields["treatments"]:
            check(
                "treatment",
                self.treated.get((obj, op)) == d
                and feedback(src_observations[d]) == op,
            )
        if {(o, op) for o, op, d in fields["treatments"]} != set(self.treated):
            missing.append("treatment")
        for obj, (site, d) in fields["placements"].items():
            check(
                "placement",
                self.place.get(obj) == site
                and command_objects(src_observations[d])[:2] == [obj, site],
            )
        if set(fields["placements"]) != set(self.place):
            missing.append("placement")
        for obj, (value, pos, d) in fields["lamps"].items():
            check("switch", obj in self.lamps and self.lamps[obj][0] == (value == "on"))
            if pos:
                check("lamp_location", self.lamps.get(obj, (None, None))[1] == pos[0])
        for idx, h in sources.items():
            check(
                "prefix_provenance",
                int(idx) < decision and sha(src_observations[int(idx)].encode()) == h,
            )
        return n, errors, missing
