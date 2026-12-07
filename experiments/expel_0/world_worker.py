"""Container entry point. Only JSON requests and official TextWorld replies cross the pipe."""

import contextlib
import json
import multiprocessing
import os
from pathlib import Path
import random
import sys
import tempfile
import traceback

import numpy as np
import yaml
import alf0_worker as old


def play(pipe, factory, path, scratch):
    # Fast Downward loads a temporary native library per environment. A fresh
    # process releases both its live mapping and the in-memory planner on close.
    instance = None
    try:
        tempfile.tempdir = scratch
        os.environ["TMPDIR"] = scratch
        random.seed(old.ENV_SEED)
        np.random.seed(old.ENV_SEED)
        factory.game_files, factory.num_games = [str(path)], 1
        instance = factory.init_env(batch_size=1)
        instance.seed(old.ENV_SEED)
        obs, info = instance.reset()
        pipe.send({"ok":True, "value":old.wire(obs, info, None, None)})
        while (command := pipe.recv()) is not None:
            obs, scores, dones, info = instance.step([command])
            pipe.send({"ok":True, "value":old.wire(obs, info, scores, dones)})
    except Exception as exc:
        traceback.print_exc()
        pipe.send({"ok":False, "error":repr(exc)})
    finally:
        if instance is not None:
            instance.close()
        pipe.close()


def main():
    out = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        old.BASE = Path("/data/json_2.1.1/valid_unseen")
        cfg = yaml.safe_load(Path("/opt/alfworld/configs/base_config.yaml").read_text())
        cfg["env"].update(type="AlfredTWEnv", domain_randomization=False, task_types=list(range(1,7)))
        cfg["general"].update(training_method="dqn", use_cuda=False)
        cfg["rl"]["training"]["max_nb_steps_per_episode"] = 20
        factory = old.get_environment("AlfredTWEnv")(cfg, train_eval="eval_out_of_distribution")
        allowed, proc, pipe, scratch = set(factory.game_files), None, None, None
        ctx = multiprocessing.get_context("fork")

        def close_episode():
            if proc is not None:
                if proc.is_alive():
                    pipe.send(None)
                proc.join()
                pipe.close()
                scratch.cleanup()

        try:
            for line in sys.stdin:
                try:
                    msg = json.loads(line)
                    if msg["op"] == "reset":
                        close_episode()
                        proc = None
                        scratch = tempfile.TemporaryDirectory(dir="/tmp")
                        path = old.BASE / msg["path"]
                        assert str(path) in allowed and old.hash_file(path) == msg["game_sha256"]
                        pipe, child = ctx.Pipe()
                        proc = ctx.Process(target=play, args=(child,factory,path,scratch.name))
                        proc.start()
                        child.close()
                        reply = pipe.recv()
                    elif msg["op"] == "step":
                        pipe.send(msg["command"])
                        reply = pipe.recv()
                    elif msg["op"] == "close":
                        print(json.dumps({"ok":True, "value":None}), file=out, flush=True)
                        break
                    else:
                        raise ValueError(msg["op"])
                except Exception as exc:
                    traceback.print_exc()
                    reply = {"ok":False, "error":repr(exc)}
                print(json.dumps(reply), file=out, flush=True)
        finally:
            close_episode()


if __name__ == "__main__":
    main()
