"""Real non-study controls and capacity/placement calibration before the freeze."""

import subprocess

from alf0_actor import advance, initial, parse, settle
from alf0_common import COMMIT, IMAGE, P, R, W, filehash, read, save, seed
from alf0_env import Worker
from alf0_model import BASE_LOCK, SAMPLING, attest, generate, post, server


def env_checks():
    selection = read(P / "sample_manifest.json")
    with Worker("smoke-positive") as e:
        cur = e.call("reset", case="smoke", expert=True)
        expert = [cur]
        commands = []
        while not cur["done"] and len(commands) < 50:
            command = cur["expert_command"]
            commands.append(command)
            cur = e.call("step", command=command)
            expert.append(cur)
        if not cur["won"]:
            raise RuntimeError("Expert smoke did not win")
    with Worker("smoke-unassisted") as e:
        first = e.call("reset", case="smoke")
        assert "expert_command" not in first
        route = [first]
        for c in commands:
            route.append(e.call("step", command=c))
        assert all(
            {k: v for k, v in x.items() if k != "expert_command"} == y
            for x, y in zip(expert, route)
        )
        base = e.call("reset", case="smoke")
        assert first == base
        bad = "go to nonexistent receptacle 9999"
        bad_result = e.call("step", command=bad)
        assert bad not in base["admissible"] and not bad_result["won"]
        negatives = [base, bad_result]
        for i in range(49):
            negatives.append(e.call("step", command="look"))
        assert negatives[-1]["done"] and not negatives[-1]["won"]
        assert settle(negatives[-1], 50, 50, "action") == "budget_exhausted"
    with Worker("smoke-recovery") as e:
        assert e.call("reset", case="smoke") == first
        for idx, c in enumerate(commands[: min(4, len(commands))], 1):
            assert e.call("step", command=c) == route[idx]
    save(
        W / "smoke/environment.json",
        dict(expert=expert, commands=commands, route=route, negative=negatives),
    )
    save(
        R / "environment_checks.json",
        dict(
            real_official_win=cur["won"],
            winning_steps=len(commands),
            held_separate=True,
            smoke_game_hash=selection["games"]["smoke"]["game_sha256"],
            expert_free_replay_all_steps=True,
            independent_process_replay_steps=min(4, len(commands)),
            identical_reset=True,
            bad_command_delivered=True,
            negative_steps=50,
            negative_done=negatives[-1]["done"],
            negative_won=negatives[-1]["won"],
            negative_score=negatives[-1]["score"],
            private_control_sha256=filehash(W / "smoke/environment.json"),
        ),
    )
    pkgs = subprocess.check_output(
        ["docker", "run", "--rm", "--network", "none", IMAGE, "pip", "freeze"],
        text=True,
    ).splitlines()
    pkgs = [("alfworld==0.5.0" if s.startswith("alfworld @") else s) for s in pkgs]
    save(
        P / "environment.lock.json",
        dict(
            official_source="https://github.com/alfworld/alfworld",
            commit=COMMIT,
            license="MIT (ALFWorld repository); see upstream dataset provenance",
            data_lock=filehash(P / "data.lock.json"),
            image_id=subprocess.check_output(
                ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
            ).strip(),
            base_image="python@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1",
            os_and_python=subprocess.check_output(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    IMAGE,
                    "sh",
                    "-c",
                    "cat /etc/os-release && python --version",
                ],
                text=True,
            ).splitlines(),
            packages=pkgs,
            pip_check=subprocess.check_output(
                ["docker", "run", "--rm", "--network", "none", IMAGE, "pip", "check"],
                text=True,
            ).strip(),
            official_config_sha256=filehash(W / "upstream/configs/base_config.yaml"),
            method="dqn",
            batch=1,
            world_seed=1729,
            shuffle_objects=False,
            actual_step_limit=50,
            network="none",
            worker_has_no_model_address=True,
        ),
    )


def calibrate():
    lock = attest()
    data = read(W / "smoke/environment.json")
    short = initial(data["route"][0])
    long = short
    # Fifty consecutive pairs drawn from a real negative control, not a demonstration.
    for i, state in enumerate(data["negative"][1:], 1):
        action = "go to nonexistent receptacle 9999" if i == 1 else "look"
        long = advance(long, "ACTION: " + action, "action", state)
    rows = []
    for layers, ctx in ((25, 32768), (99, 16384), (99, 32768), (99, 8192)):
        tag = f"cal-{layers}-{ctx}"
        target = W / "smoke" / (tag + ".json")
        if target.exists():
            rows.append(read(target))
            continue
        trial = dict(tag=tag, layers=layers, context=ctx, calls=[])
        try:
            with server(tag, layers, ctx) as placement:
                trial.update(
                    offloaded=placement["offloaded"],
                    total_layers=placement["total_layers"],
                    output_layer_offloaded=placement["output_layer_offloaded"],
                )
                assert (
                    post("/apply-template", dict(messages=short, **SAMPLING))["prompt"]
                    .rstrip()
                    .endswith("</think>")
                )
                for j, msgs in enumerate((short, short, long)):
                    ident = tag + f"-{j + 1}"
                    resp, m = generate(
                        W / "http" / "calibration",
                        ident,
                        msgs,
                        seed("ALF0-calibration")["actual"],
                        ctx,
                    )
                    ch = resp["choices"][0]
                    kind, cmd = parse(ch)
                    state = data["route"][0] if j < 2 else data["negative"][-1]
                    trial["calls"].append(
                        dict(
                            timings=m["timings"],
                            usage=m["usage"],
                            http_s=m["http_s"],
                            action_kind=kind,
                            legal_in_probe_state=cmd in state["admissible"],
                            reasoning_present=bool(
                                ch["message"].get("reasoning_content")
                            ),
                            request_sha256=m["request_sha256"],
                            response_sha256=m["response_sha256"],
                        )
                    )
            trial["stable"] = (
                all(
                    c["action_kind"] in ("action", "stop")
                    and not c["reasoning_present"]
                    for c in trial["calls"]
                )
                and trial["calls"][2]["usage"]["prompt_tokens"] + 512 < ctx
            )
        except (RuntimeError, AssertionError) as exc:
            trial.update(stable=False, issue=type(exc).__name__ + " " + str(exc))
        sample_files = sorted((W / "system").glob(tag + "-*.json"))
        sysrec = read(sample_files[-1])
        sample = sysrec["samples"]
        trial.update(
            load_s=sysrec.get("load_s"),
            vram_peak_mib=max(x["vram_mib"] for x in sample),
            minimum_free_ram_bytes=min(x["ram_available"] for x in sample),
            pagefile_peak_bytes=max(x["pagefile_used"] for x in sample),
            gpu_peak_pct=max(x["gpu_pct"] for x in sample),
            pcie_max_generation=max(x["pcie_gen"] for x in sample),
            timing_s=sum(c["http_s"] for c in trial["calls"]),
        )
        save(target, trial)
        rows.append(trial)
        print(tag, trial["stable"], round(trial["timing_s"], 2), flush=True)
    eligible = [r for r in rows if r["stable"] and r["context"] >= 16384]
    if not eligible:
        eligible = [r for r in rows if r["stable"]]
    assert eligible
    # If timings differ by at most 5%, prefer the larger verified window.
    best = min(r["timing_s"] for r in eligible)
    chosen = max(
        (r for r in eligible if r["timing_s"] <= 1.05 * best),
        key=lambda r: (r["context"], -r["timing_s"]),
    )
    fixed = dict(layers=chosen["layers"], context=chosen["context"])
    with server("smoke-model", **fixed) as placement, Worker("smoke-model") as e:
        obs = e.call("reset", case="smoke")
        wire = initial(obs)
        steps = []
        for i in range(3):
            r, m = generate(
                W / "http" / "smoke",
                f"live-{i + 1}",
                wire,
                seed(f"ALF0-live-smoke-{i + 1}")["actual"],
                fixed["context"],
            )
            raw = r["choices"][0]["message"]["content"]
            kind, c = parse(r["choices"][0])
            before = obs
            if kind == "action":
                obs = e.call("step", command=c)
            steps.append(
                dict(
                    kind=kind,
                    was_admissible=c in before["admissible"],
                    before=before,
                    after=obs,
                    raw=raw,
                )
            )
            if settle(obs, i + 1, sum(x["kind"] == "action" for x in steps), kind):
                break
            wire = advance(wire, raw, kind, obs)
        assert any(x["was_admissible"] for x in steps)
    save(W / "smoke/model_game.json", steps)
    baseline = read(W / "install/host-preflight.json")
    save(
        R / "hardware_preflight.json",
        dict(
            baseline=baseline,
            candidates=rows,
            chosen=fixed,
            choice_rule="Verified normal protocol, 50-pair synthetic capacity with 512 spare; prefer >=16384, minimum three-call sum; within 5% choose larger window.",
            synthetic_history_pairs=50,
            smoke_model_steps=len(steps),
            smoke_admissible=sum(s["was_admissible"] for s in steps),
        ),
    )
    save(
        P / "model.lock.json",
        dict(
            **fixed,
            weight_sha256=lock["model"]["artifacts"][0]["sha256"],
            weight_bytes=lock["model"]["artifacts"][0]["bytes"],
            gguf_revision=lock["model"]["revision"],
            llama_commit=lock["model"]["commit"],
            binary_sha256=lock["model"]["binaries"]["llama-server.exe"],
            template_sha256=lock["template_sha256"],
            all_binaries_lock=filehash(BASE_LOCK),
            sampling=SAMPLING,
            defaults=placement["defaults"],
            argv=placement["args"][3:],
            offloaded=placement["offloaded"],
            cache="single slot; new process per game repeat",
            kv="q8_0",
            embedding_loaded=False,
        ),
    )


if __name__ == "__main__":
    import sys

    {"environment": env_checks, "model": calibrate}[sys.argv[1]]()
