"""Run each distinct frozen request on its own real target, using durable upstream call and world checkpoints."""

from collections import defaultdict
from common2 import (COHORTS, HERE, ONE, OUT, ROOT, WORK, configure_model, digest, examples, filehash,
                     first_request, gzip_rows, jsonl, lines, outcome, prior_inputs, read, read_gzip)


def check_freeze():
    lock = read(OUT / "freeze.json")
    for folder, section in ((HERE,"code"), (OUT,"files")):
        for name, value in lock[section].items():
            assert filehash(folder / name) == value, name
    blind = read(OUT / "blind_complete.json")
    assert blind["freeze_sha256"] == filehash(OUT / "freeze.json")
    assert all(filehash(OUT / name) == value for name,value in blind["files"].items())
    return filehash(OUT / "freeze.json")


def validate(r, spec, contents):
    assert (r["task_id"], r["game_id"], digest(r["initial"])) == (
        spec["target_task_id"], spec["target_game_id"], spec["reset_sha256"])
    assert r["used_rules"] and digest(first_request(r)) == spec["request_sha256"]
    assert [digest(contents[h]) for h in r["selected_ids"]] == spec["rendered_example_sha256"]
    return outcome(r)


def run_episodes():
    from capacity import repeat_episode
    from games1 import worker_for
    signature = check_freeze()
    plan = read(OUT / "intervention_manifest.json")
    model = configure_model()
    contents = examples()
    rules = read(ONE / "final_rules_p1.json")["rules"]
    groups = defaultdict(list)
    for key,e in plan["executions"].items():
        groups[e["target_task_id"]].append((key, e))
    index = []
    number_new = 0
    with model.serving():
        assert read(OUT / "model_runtime.json") == read(ONE / "model_runtime.json")
        for c,split in COHORTS.items():
            games,resets,_ = prior_inputs(c)
            library = {}
            with worker_for(split, "transfer-"+c.lower()) as worker:
                for g in games:
                    tid = g["task_id"]
                    shard = OUT / "episodes" / (tid + ".jsonl.gz")
                    saved = {v["execution_id"]:v["episode"] for v in read_gzip(shard)} if shard.exists() else {}
                    new = []
                    for key, spec in groups[tid]:
                        if spec["existing"]:
                            ref = spec["existing"][0]
                            if ref["path"] not in library:
                                library[ref["path"]] = lines(ROOT / ref["path"])
                            row = library[ref["path"]][ref["line"]-1]
                            location = dict(**ref, origin="published")
                        else:
                            row = saved.get(key)
                            if row is None:
                                ids = spec["example_ids"]
                                q = dict(selected_trajectory_ids=ids, selected_trajectory_contents=[contents[h] for h in ids])
                                row = repeat_episode(worker, g, resets[tid], "E3", rules, q, signature,
                                                     WORK / "episodes" / key)
                            assert row["freeze_id"] == signature
                            new.append(dict(execution_id=key, episode=row))
                            number_new += 1
                            location = dict(path="experiments/expel_2/outputs/episodes/"+shard.name,
                                            line=len(new), origin="new", selected_ids=row["selected_ids"])
                        metrics = validate(row, spec, contents)
                        index.append(dict(execution_id=key, target_task_id=tid, target_game_id=g["game_id"],
                            reset_sha256=spec["reset_sha256"], request_sha256=spec["request_sha256"],
                            episode_sha256=digest(row), **location, **metrics))
                    if new and not shard.exists():
                        gzip_rows(shard, new)
                    if saved:
                        assert set(saved) == {v["execution_id"] for v in new}
                    print(f"Actor {tid}, distinct receipts {len(index)}, new {number_new}", flush=True)
    assert len(index) == len(plan["executions"])
    jsonl(OUT / "intervention_episodes.jsonl", index)
