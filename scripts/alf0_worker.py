"""Linux JSONL adapter for the official ALFWorld environment. No model or network client."""

import collections
import contextlib
import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
import yaml
from alfworld.agents.environment import get_environment
from alfworld.agents.environment.alfred_tw_env import TASK_TYPES

BASE = Path("/data/json_2.1.1/train")
ENV_SEED = 1729


def hash_file(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def factory(expert=False):
    with open("/opt/alfworld/configs/base_config.yaml") as f:
        cfg = yaml.safe_load(f)
    cfg["env"].update(
        type="AlfredTWEnv",
        domain_randomization=False,
        task_types=list(range(1, 7)),
        expert_type="handcoded",
    )
    cfg["general"].update(training_method="dagger" if expert else "dqn", use_cuda=False)
    for algorithm in ("dagger", "rl"):
        cfg[algorithm]["training"]["max_nb_steps_per_episode"] = 50
    return get_environment("AlfredTWEnv")(cfg, train_eval="train")


def catalog():
    f = factory()
    accepted = set(map(Path, f.game_files))
    rows = []
    excluded = collections.Counter()
    taxonomy = {key: k for k, key in TASK_TYPES.items()}
    for meta in sorted(BASE.rglob("traj_data.json")):
        game = meta.with_name("game.tw-pddl")
        path = game.relative_to(BASE).as_posix()
        if game not in accepted:
            if "movable" in str(game) or "Sliced" in str(game):
                reason = "movable_or_sliced"
            elif not game.exists():
                reason = "missing_game"
            elif json.loads(meta.read_bytes())["task_type"] not in taxonomy:
                reason = "other_family"
            else:
                reason = "missing_or_false_solvable"
            excluded[reason] += 1
            continue
        kind = taxonomy[json.loads(meta.read_bytes())["task_type"]]
        h = hashlib.sha256(("ALF0-v1|train|" + path).encode()).hexdigest()
        rows.append(
            dict(
                path=path,
                kind=kind,
                key=h,
                game_sha256=hash_file(game),
                metadata_sha256=hash_file(meta),
                initial_sha256=hash_file(meta.with_name("initial_state.pddl")),
            )
        )
    assert len(rows) == len(accepted) == len(
        {r["path"] for r in rows}
    ) and f.num_games == len(rows)
    return {
        "eligible": sorted(rows, key=lambda r: (r["key"], r["path"])),
        "excluded": dict(excluded),
        "raw": len(rows) + sum(excluded.values()),
    }


def wire(ob, info, score, done, expert=False):
    won = info["won"][0]
    assert isinstance(won, (bool, np.bool_))
    out = dict(
        observation=str(ob[0]),
        admissible=list(map(str, info["admissible_commands"][0])),
        won=bool(won),
        score=None if score is None else float(score[0]),
        done=False if done is None else bool(done[0]),
    )
    if info.get("extra.gamefile"):
        game = info["extra.gamefile"][0]
        if game:
            out["game_id"] = hashlib.sha256(
                Path(game).relative_to(BASE).as_posix().encode()
            ).hexdigest()
    if expert:
        out["expert_command"] = (
            info["extra.expert_plan"][0][0] if not out["done"] else None
        )
    return out


def main():
    instance = None
    expert = False
    out = sys.stdout
    # Upstream progress, prints and diagnostics must never pollute the JSONL channel.
    with contextlib.redirect_stdout(sys.stderr):
        try:
            for line in sys.stdin:
                try:
                    msg = json.loads(line)
                    if msg["op"] == "catalog":
                        response = catalog()
                    elif msg["op"] == "reset":
                        if instance:
                            instance.close()
                        mapping = json.loads(Path("/data/selected.json").read_bytes())
                        alias = msg["case"]
                        expert = bool(msg.get("expert", False))
                        if expert and alias != "smoke":
                            raise ValueError("Expert restricted to smoke game")
                        relative = mapping[alias]["path"]
                        game = BASE / relative
                        assert hash_file(game) == mapping[alias]["game_sha256"]
                        random.seed(ENV_SEED)
                        np.random.seed(ENV_SEED)
                        f = factory(expert)
                        assert str(game) in f.game_files
                        f.game_files = [str(game)]
                        f.num_games = 1
                        instance = f.init_env(batch_size=1)
                        instance.seed(ENV_SEED)
                        obs, info = instance.reset()
                        response = wire(obs, info, None, None, expert)
                        assert (
                            response["game_id"]
                            == hashlib.sha256(relative.encode()).hexdigest()
                        )
                    elif msg["op"] == "step":
                        if instance is None:
                            raise RuntimeError("reset required")
                        obs, scores, dones, info = instance.step([msg["command"]])
                        response = wire(obs, info, scores, dones, expert)
                    elif msg["op"] == "close":
                        print(
                            json.dumps({"ok": True, "value": None}),
                            file=out,
                            flush=True,
                        )
                        break
                    else:
                        raise ValueError("Unknown operation")
                    result = {"ok": True, "value": response}
                except Exception as exc:
                    import traceback

                    traceback.print_exc(file=sys.stderr)
                    result = {
                        "ok": False,
                        "error": type(exc).__name__ + ": " + str(exc),
                    }
                print(json.dumps(result, ensure_ascii=True), file=out, flush=True)
        finally:
            if instance:
                instance.close()


if __name__ == "__main__":
    main()
