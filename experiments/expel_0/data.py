"""Import sealed ALF1 decisions and pre-register independent ALFWorld instances."""

from collections import Counter, defaultdict
import json
import re

from expel_paths import DATA, OUT, ROOT, SEED, filehash, game_task, jsonl, lines, packed, read, save, sha
import upstream as official
from alf0_actor import FORMAT
from model import tokens


def prepare_pool():
    sealed = read(ROOT / "protocol/alf1/core_seal.json")["files"]
    records = {r["run"]: r for r in lines(ROOT / "reports/alf1/task_results.jsonl") if r["phase"] == "core"}
    identities = read(ROOT / ".local/alf1/selected/selected.json")
    assert len(sealed) == 90 and sealed.keys() == records.keys()
    pool = []
    for tid in sorted(sealed):
        public = records[tid]
        folder = ROOT / ".local/alf1/episodes" / tid
        result = read(folder / "result.json")
        assert sealed[tid] == filehash(folder / "result.json") == public["source_result_sha256"]
        reset = read(folder / "reset.json")
        before = previous = sha(packed(reset))
        identity = identities[result["case"]]
        assert reset["game_id"] == sha(identity["path"].encode()) and before == public["reset_sha256"]
        task = game_task(reset)
        trajectory, transcript = [], []
        ins = outs = 0
        events = sorted(folder.glob("d*.event.json"))
        assert len(events) == public["decisions"]
        for path, sealed_event in zip(events, result["source_hashes"], strict=True):
            assert filehash(path) == sealed_event
            e = read(path)
            assert e["before_sha256"] == before and e["previous_event"] == previous
            previous, before = sha(packed(e)), sha(packed(e["after"]))
            res_path = folder / "http" / (e["id"] + ".response.json")
            assert filehash(res_path) == e["response_sha256"]
            response = read(res_path)
            usage = response["usage"]
            msg = response["choices"][0]["message"]
            assert (msg["content"] or "") == e["raw"]
            ins += usage["prompt_tokens"]
            outs += usage["completion_tokens"]
            action, after = e["command"], e["after"]
            feedback = after["observation"] if action is not None else FORMAT
            if action is not None:
                transcript.extend(["> " + action, feedback])
            else:
                transcript.extend(["[ALF1 unparsed output] " + e["raw"], feedback])
            trajectory.append(dict(decision=e["decision"], thought=msg.get("reasoning_content") or None,
                                   action=action, raw_model_output=e["raw"], kind=e["kind"],
                                   observation=after["observation"] if action is not None else None,
                                   actor_feedback=feedback, score=after["score"], reward=None, done=after["done"],
                                   won=after["won"], input_tokens=usage["prompt_tokens"],
                                   output_tokens=usage["completion_tokens"], source_event_sha256=sealed_event))
        assert trajectory[-1]["won"] == result["won"] == public["won"]
        assert sum(s["action"] is not None for s in trajectory) == public["steps"]
        assert (ins, outs) == (public["input_tokens"], public["generated_tokens"]) and result["fault"] is None
        body = "\n".join(transcript)
        pool.append(dict(trajectory_id=tid, game_id=reset["game_id"], game_alias=result["case"],
                         game_path=identity["path"], game_sha256=identity["game_sha256"],
                         initial_sha256=identity["initial_sha256"], reset_sha256=public["reset_sha256"],
                         task_description=task, task_type=official.utils.get_env_name_from_gamefile(identity["path"]),
                         initial_observation=reset["observation"], trial_id=result["repeat"],
                         success=public["won"], termination_reason=result["status"], trajectory=trajectory,
                         trajectory_text=body, env_steps=public["steps"], source_input_tokens=ins,
                         source_output_tokens=outs, trajectory_tokens=tokens(body), source_sha256=sealed[tid]))
    by_game = defaultdict(list)
    participation = {r["trajectory_id"]: {"learning_calls": [], "retrieval_candidate": r["success"]} for r in pool}
    for row in pool:
        by_game[row["game_alias"]].append(row)
    calls, first = [], []
    game_kinds = Counter()
    for alias, trials in by_game.items():
        assert len({(r["game_id"], r["initial_sha256"], r["reset_sha256"], r["task_description"]) for r in trials}) == 1
        wins = [r["trajectory_id"] for r in trials if r["success"]]
        fails = [r["trajectory_id"] for r in trials if not r["success"]]
        game_kinds["mixed" if wins and fails else "success_only" if wins else "failure_only"] += 1
        for w in wins:
            for f in fails:
                calls.append(dict(stage="compare", game_alias=alias, trajectory_ids=[w, f]))
        if wins:
            first.append(wins[0])
    for ids in official.success_batches(first, len(by_game), SEED):
        calls.append(dict(stage="success", trajectory_ids=ids))
    for i, call in enumerate(calls, 1):
        call["call_id"] = f"L{i:03}"
        for tid in call["trajectory_ids"]:
            participation[tid]["learning_calls"].append(call["call_id"])
    for r in pool:
        r.update(participation[r["trajectory_id"]])
    jsonl(OUT / "experience_pool.jsonl", pool)
    save(OUT / "learning_plan.json", dict(seed=SEED, calls=calls, trajectory_participation=participation))
    save(OUT / "dataset_summary.json", dict(trajectories=len(pool), games=len(by_game),
         successes=sum(r["success"] for r in pool), failures=sum(not r["success"] for r in pool),
         game_outcomes=game_kinds, by_task_type={k: dict(games=len({r["game_id"] for r in pool if r["task_type"]==k}),
         trajectories=sum(r["task_type"]==k for r in pool), successes=sum(r["task_type"]==k and r["success"] for r in pool)) for k in official.alf.PREFIXES},
         missing_fields={"reward": "Only cumulative environment score is exposed.", "thought": "ALF1 action-only, thinking disabled. Missing thoughts are null."},
         unparsed_source_decisions=sum(s["kind"]=="format" for r in pool for s in r["trajectory"]),
         invalid_records=[], per_trajectory=[{k:r[k] for k in ("trajectory_id","game_alias","success","env_steps","trajectory_tokens",
         "source_input_tokens","source_output_tokens")} for r in pool]))


def identity(split, path):
    game = DATA / split / path
    initial = game.with_name("initial_state.pddl")
    clean = re.sub(r";[^\n]*", "", initial.read_text(encoding="utf8").lower())
    facts = clean.split("(:init", 1)[1].split("(:goal", 1)[0]
    atoms = sorted(" ".join(s.split()) for s in re.findall(r"\(([^()]+)\)", facts))
    assert atoms
    signature = path.split("/")[0].rsplit("-", 1)[0].lower()
    return dict(game_id=sha(path.encode()), game_sha256=filehash(game), initial_sha256=filehash(initial),
                metadata_sha256=filehash(game.with_name("traj_data.json")),
                initial_goal_fingerprint=sha(packed([signature, atoms])))


def static_matches(task, metadata, family):
    # Examples lack paths. Match the room inventory, task family and target(s)
    # even when two textual realizations of the same goal use different verbs.
    room = task.splitlines()[0]
    params = metadata["pddl_params"]
    targets = [params["object_target"], params["parent_target"] or params["toggle_target"]]
    return [f"static/{family}/{i}" for i, ex in enumerate(official.alf.FEWSHOTS[family])
            if ex.splitlines()[0] == room and all(re.search(r"\b"+re.escape(v.lower())+r"\b", ex.splitlines()[1].lower())
                                                 for v in targets if v)]


def prepare_manifest():
    prior = []
    for phase in ("alf0", "alf1", "alf2", "alf3"):
        for alias, row in read(ROOT / f".local/{phase}/selected/selected.json").items():
            prior.append(dict(source=phase, alias=alias, path=row["path"], **identity("train", row["path"])))
    keys = ("path", "game_id", "game_sha256", "metadata_sha256", "initial_sha256", "initial_goal_fingerprint")
    official_list = json.loads(official.source("data/alfworld/alfworld_tasks_suffix.json"))
    local = {}
    for p in (DATA / "valid_unseen").rglob("game.tw-pddl"):
        path = p.relative_to(DATA / "valid_unseen").as_posix()
        if "movable" not in path and "Sliced" not in path and read(p)["solvable"]:
            local[path] = read(p.with_name("traj_data.json"))
    assert set(local) == {r["gamefile"].split("valid_unseen/")[1] for r in official_list}
    scheduled, excluded = [], []
    for i, row in enumerate(official_list):
        path = row["gamefile"].split("valid_unseen/")[1]
        task = row["goal"].split("___")[0]
        family = official.utils.get_env_name_from_gamefile(path)
        item = dict(task_id=f"U{i+1:03}", path=path, official_task=task, task_type=family,
                    **identity("valid_unseen", path))
        matches = [dict(source=other.get("source", "same_split"), id=other.get("alias", other.get("task_id")),
                        keys=[k for k in keys if item[k]==other[k]]) for other in [*prior,*scheduled]
                   if any(item[k]==other[k] for k in keys)]
        static = static_matches(task, local[path], family)
        if matches or static:
            excluded.append(dict(**item, identity_matches=matches, possible_static_matches=static))
        else:
            scheduled.append(item)
    assert {r["game_id"] for r in prior}.isdisjoint(r["game_id"] for r in scheduled)
    assert len({r["task_type"] for r in scheduled}) == 6
    save(OUT / "test_manifest.json", dict(split="valid_unseen", source="official ExpeL ordering",
         raw_metadata=sum(1 for _ in (DATA/"valid_unseen").rglob("traj_data.json")), eligible=len(local),
         prior_diagnostic_sets=["ALF2 C series reused by ALF2-R", "ALF3 D series"],
         prior_identities=prior, identity_checks=list(keys), static_check="Room inventory + task family + object and destination",
         excluded=excluded, games=scheduled))
