"""Publish baseline exposure witnesses and independently replay cohort exclusions offline."""

import re
from study import BASE_OUT, OUT, filehash, read, save, sha

IDENTITY_FIELDS = (
    "path",
    "game_id",
    "game_sha256",
    "initial_sha256",
    "metadata_sha256",
    "initial_goal_fingerprint",
)


def collect_witnesses():
    from games1 import historic_exposures
    from expel_paths import DATA

    manifest = read(OUT / "independent_manifest.json")
    earlier = [
        dict(game_id=r["game_id"], visible_text=r["known_task"])
        for r in historic_exposures()
        if r["source"] != "expel0"
    ]
    targets = {}
    for r in manifest["games"] + manifest["exclusions"]:
        metadata = (DATA / "valid_seen" / r["path"]).with_name("traj_data.json")
        assert filehash(metadata) == r["metadata_sha256"]
        params = read(metadata)["pddl_params"]
        targets[r["task_id"]] = [
            v.lower()
            for v in (
                params["object_target"],
                params["parent_target"] or params["toggle_target"],
            )
            if v
        ]
    save(
        OUT / "cohort_audit_inputs.json",
        dict(earlier_visible_tasks=earlier, candidate_static_match_targets=targets),
    )


def verify_cohort():
    old = read(BASE_OUT / "test_manifest.json")
    manifest = read(OUT / "independent_manifest.json")
    witnesses = read(OUT / "cohort_audit_inputs.json")
    earlier = {
        r["game_id"]: r["visible_text"] for r in witnesses["earlier_visible_tasks"]
    }
    prior = [
        (r, earlier[r["game_id"]], r["source"], r["alias"])
        for r in old["prior_identities"]
    ]
    prior.extend((r, r["official_task"], "expel0", r["task_id"]) for r in old["games"])
    assert len(earlier) == 85 and len(prior) == manifest["historic_game_count"] == 219
    assert [
        dict(source=s, id=i, game_id=r["game_id"], visible_sha256=sha(t.encode()))
        for r, t, s, i in prior
    ] == manifest["historical_exposure_ids"]
    static = {
        d["shortest_id"]: d["task"].splitlines()[:2]
        for d in read(BASE_OUT / "retrieval_catalog.json")["docs"]
        if d["shortest_id"].startswith("static/")
    }
    assert len(static) == 12
    kept, excluded = manifest["games"], manifest["exclusions"]
    games = sorted(kept + excluded, key=lambda r: r["path"])
    assert len(games) == manifest["candidate_files"] == 140
    assert [r["task_id"] for r in games] == [
        f"V{i:03}" for i in range(1, len(games) + 1)
    ]
    kept_ids = {r["task_id"] for r in kept}
    seen = []
    for r in games:
        text = r["official_task"]
        room = text.splitlines()[0]
        goal = r["path"].split("/")[0].rsplit("-", 1)[0].lower()
        assert r["visible_sha256"] == sha(text.encode()) and r["game_id"] == sha(
            r["path"].encode()
        )
        matches = []
        for oldrow, oldtext, source, alias in prior:
            keys = [k for k in IDENTITY_FIELDS if r[k] == oldrow[k]]
            if text == oldtext:
                keys.append("same_visible_text")
            if (
                room == oldtext.splitlines()[0]
                and goal == oldrow["path"].split("/")[0].rsplit("-", 1)[0].lower()
            ):
                keys.append("same_visible_room_and_semantic_goal")
            if keys:
                matches.append(dict(source=source, id=alias, matches=keys))
        for prev in seen:
            keys = [k for k in IDENTITY_FIELDS if r[k] == prev[k]]
            if keys:
                matches.append(
                    dict(source="same_split_instance", id=prev["task_id"], matches=keys)
                )
        terms = witnesses["candidate_static_match_targets"][r["task_id"]]
        assert terms
        static_matches = [
            s
            for s, (layout, task) in static.items()
            if s.split("/")[1] == r["task_type"]
            and layout == room
            and all(
                re.search(r"\b" + re.escape(t) + r"\b", task.lower()) for t in terms
            )
        ]
        assert matches == r.get("prior_matches", []) and static_matches == r.get(
            "static_matches", []
        )
        assert (r["task_id"] in kept_ids) == (not matches and not static_matches)
        if r["task_id"] in kept_ids:
            seen.append(r)
    assert seen == kept and len(kept) == 128 and len(excluded) == 12
