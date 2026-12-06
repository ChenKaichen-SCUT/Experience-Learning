"""ALF1 receipt measures scoped to the independent ALF2 receipt store. Preserve its published field definitions."""

import re
from collections import Counter
from alf2r_common import W, digest, filehash, read, sha
from alf1_metrics import (
    TEMPLATE,
    command_objects,
    matches,
    format_reason,
    first,
    streak,
)
from analyze_alf0 import feedback, labeled, seconds, surface, verb


def episode_metrics(res, labels, mapping):
    run, case = res["run"], res["case"]
    dest = W / "episodes" / run
    cur = read(dest / "reset.json")
    initial = cur
    goal = mapping[case]["path"].split("/")[0].lower().split("-")
    target, receiver = goal[1], goal[3]
    target_op = {3: "clean", 4: "heat", 5: "cool"}.get(res["kind"])
    history = []
    metas = []
    seen_cmd = set()
    seen_states = set()
    visits = set()
    visible_entities = set(command_objects(cur["observation"]))
    available_ever = set()
    writes = 0.0
    held = None
    seen_receivers = set()
    for path in sorted(dest.glob("d*.event.json")):
        e = read(path)
        cmd, after = e["command"], e["after"]
        op = e["kind"]
        menu = cur["admissible"]
        after_menu = after["admissible"]
        entities = command_objects(cmd)
        operands = entities + [None, None]
        obj, site = operands[:2]
        movement = verb(cmd)
        sent = op == "action"
        listed = e["admissible_before"]
        response = feedback(after["observation"]) if sent else op
        nothing = sent and after["observation"].strip() == "Nothing happens."
        is_target = matches(obj, target)
        all_after = set(command_objects(after["observation"]))
        confirmed_target = is_target and obj in all_after
        picked = sent and response == "take" and confirmed_target
        processed = (
            sent
            and target_op is not None
            and response == target_op
            and confirmed_target
        )
        placed = (
            sent
            and response == "place"
            and confirmed_target
            and matches(site, receiver)
            and site in all_after
        )
        lamp = (
            sent
            and res["kind"] == 2
            and movement == "use"
            and response == "toggle"
            and matches(obj, receiver)
            and obj in all_after
            and matches(held, target)
        )
        pre, post = surface(cur), surface(after)
        readable = labeled(cmd, labels)

        def take_op(cmds):
            return any(s.startswith("take " + target + " ") for s in cmds)

        opened = sent and response == "open"
        available = take_op(menu)
        arrivals = bool(sent and movement == "go" and response == "arrive")
        after_mentions_target = sent and any(matches(x, target) for x in all_after)
        held_take = bool(
            held
            and is_target
            and movement == "take"
            and nothing
            and not any(x.startswith("take ") for x in menu)
            and any(x.startswith("move " + held + " to ") for x in menu)
        )
        prev_avail = bool(cmd and cmd in available_ever and cmd not in menu)
        progress = []
        if picked:
            progress.append("target_pickup")
        if processed:
            progress.append("required_processing")
        if placed:
            progress.append("target_placed_in_requested_destination")
        if lamp:
            progress.append("lamp_used_while_holding_target")
        if after["won"]:
            progress.append("official_win")
        local = e["origin"] == "model"
        meta = None
        if local:
            meta = read(dest / "http" / (e["id"] + ".meta.json"))
            metas.append(meta)
            writes += meta.get("request_and_dispatch_write_s", 0) + meta.get(
                "response_write_s", 0
            )
        wf = dest / (e["id"] + ".write.json")
        if wf.exists():
            writes += read(wf)["seconds"]
        history.append(
            dict(
                run=run,
                case=case,
                phase=res["phase"],
                d=e["decision"],
                step=e["steps"],
                origin=e["origin"],
                actual_model_seed=e["seed"]["actual"] if e["seed"] else None,
                kind=op,
                format_reason=format_reason(e["raw"]) if op == "format" else None,
                action=readable,
                verb=movement,
                raw_sha256=sha(e["raw"].encode()),
                command_sha256=sha(cmd.encode()) if cmd is not None else None,
                dispatched=sent,
                listed=listed,
                feedback=response,
                nothing=nothing,
                off_menu_rejected=bool(nothing and listed is False),
                ordinary_template=bool(TEMPLATE.fullmatch(cmd)) if cmd else None,
                was_available_earlier=prev_avail,
                observable_same=pre == post,
                repeat_command=sent and cmd in seen_cmd,
                repeat_from_same_surface=sent and (pre, cmd) in seen_states,
                new_arrival=arrivals and obj not in visits,
                revisit=arrivals and obj in visits,
                newly_named_entities=len(all_after - visible_entities) if sent else 0,
                target_mentioned=after_mentions_target,
                target_pickup_listed_before=available,
                target_pickup_newly_listed=not available and take_op(after_menu),
                held_non_target_before=bool(held and not matches(held, target)),
                hand_precondition_evidence=held_take,
                distinct_target_delivered=placed and obj not in seen_receivers,
                goal_events=progress,
                opened=opened,
                legal_travel_options=sum(c.startswith("go to ") for c in menu),
                menu_size=len(menu),
                pre_surface=pre,
                post_surface=post,
                before_sha256=digest(cur),
                after_sha256=digest(after),
                menu_sha256=digest(menu),
                response_observation_sha256=sha(after["observation"].encode()),
                prefix_sha256=e["prefix_sha256"],
                visible_sha256=e["visible_sha256"],
                request_sha256=e["request_sha256"],
                response_sha256=e["response_sha256"],
                event_file_sha256=filehash(path),
                canonical_event_sha256=digest(e),
                chain_previous=e["previous_event"],
                won=after["won"],
                done=after["done"],
                score=after["score"],
                env_s=e["env_s"],
            )
        )
        if arrivals:
            visits.add(obj)
        if placed:
            seen_receivers.add(obj)
        if response == "take":
            held = obj
        if response == "place":
            held = None
        if sent:
            seen_cmd.add(cmd)
            seen_states.add((pre, cmd))
            visible_entities.update(all_after)
        available_ever.update(menu)
        cur = after

    def n(key):
        return sum(bool(e[key]) for e in history)

    recs = [
        (a, b) for a, b in zip(history, history[1:]) if a["nothing"] and b["dispatched"]
    ]
    scores = dict(
        format_errors=sum(e["kind"] == "format" for e in history),
        stops=sum(e["kind"] == "stop" for e in history),
        listed=sum(e["listed"] is True for e in history),
        unlisted=sum(e["listed"] is False for e in history),
        nothing=n("nothing"),
        off_menu_rejected=n("off_menu_rejected"),
        listed_nothing=sum(e["listed"] is True and e["nothing"] for e in history),
        off_menu_other_feedback=sum(
            e["listed"] is False and not e["nothing"] for e in history
        ),
        noncanonical_reject=sum(
            e["nothing"] and not e["ordinary_template"] for e in history
        ),
        changed_after_refusal=sum(
            b["listed"] is True and b["command_sha256"] != a["command_sha256"]
            for a, b in recs
        ),
        comparable_after_refusal=len(recs),
        repeat_commands=n("repeat_command"),
        repeat_same_surface=n("repeat_from_same_surface"),
        unchanged=sum(e["dispatched"] and e["observable_same"] for e in history),
        longest_repeated_command=streak(
            history, lambda e: e["command_sha256"] if e["dispatched"] else None
        ),
        longest_rejected_command=streak(
            history, lambda e: e["command_sha256"] if e["nothing"] else None
        ),
        longest_legal_stagnation=streak(
            history, lambda e: True if e["listed"] and e["observable_same"] else None
        ),
        longest_unchanged=streak(
            history,
            lambda e: True if e["dispatched"] and e["observable_same"] else None,
        ),
        first_new_arrival=first(history, "new_arrival"),
        first_new_named_entity=first(history, "newly_named_entities"),
        first_target_option=first(history, "target_pickup_listed_before"),
        first_target_mentioned=first(history, "target_mentioned"),
        first_target_progress=first(history, "goal_events"),
        goal_progress=[(e["d"], e["goal_events"]) for e in history if e["goal_events"]],
        hand_precondition=n("hand_precondition_evidence"),
        previously_available_rejections=sum(
            e["was_available_earlier"] and e["nothing"] for e in history
        ),
        revisits=n("revisit"),
        new_destinations=len(visits),
        actions_by_verb=dict(Counter(e["verb"] for e in history if e["dispatched"])),
        feedback_by_category=dict(Counter(e["feedback"] for e in history)),
    )
    system = [read(f) for f in sorted((W / "system").glob(run + "-*.json"))]
    samples = [s for rec in system for s in rec["samples"]]

    def maximum(key):
        return max((s[key] for s in samples if key in s), default=None)

    row = {
        k: res[k]
        for k in (
            "run",
            "case",
            "kind",
            "phase",
            "arm",
            "repeat",
            "run_seed",
            "world_seed",
            "status",
            "won",
            "steps",
            "decisions",
            "start_utc",
            "end_utc",
        )
    }
    row.update(
        scores,
        source_result_sha256=filehash(dest / "result.json"),
        reset_sha256=digest(initial),
        fault_category=(res["fault"] or "").split(":")[0] or None,
        local_generations=len(metas),
        input_tokens=sum(m["usage"]["prompt_tokens"] for m in metas),
        generated_tokens=sum(m["usage"]["completion_tokens"] for m in metas),
        uncached_tokens=sum(m["timings"]["prompt_n"] for m in metas),
        cached_tokens=sum(m["timings"]["cache_n"] for m in metas),
        max_input_tokens=max((m["counted"] for m in metas), default=0),
        wall_s=seconds(res["start_utc"], res["end_utc"]),
        load_s=sum(r["load_s"] for r in system),
        http_s=sum(m["http_s"] for m in metas),
        prefill_s=sum(m["timings"]["prompt_ms"] for m in metas) / 1000,
        decode_s=sum(m["timings"]["predicted_ms"] for m in metas) / 1000,
        env_s=sum(e["env_s"] for e in history),
        write_s=writes,
        gpu_peak_mib=maximum("vram_mib"),
        gpu_peak_pct=maximum("gpu_pct"),
        gpu_peak_c=maximum("gpu_temperature_c"),
        rss_peak=maximum("generator_rss_bytes"),
        ram_min_bytes=min((s["ram_available"] for s in samples), default=None),
        actual_resumes=len(list(dest.glob("resume-*.json"))),
    )
    row["other_s"] = row["wall_s"] - sum(
        row[k] for k in ("load_s", "http_s", "env_s", "write_s")
    )
    return row, history
