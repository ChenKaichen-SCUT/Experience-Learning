"""Sum local receipts by phase. Report elapsed spans separately from nested timings."""

from alf2r_common import P, R, W, lines, read, save
from analyze_alf0 import seconds, dist


def calculate():
    checked = read(R / "replay_verification.json")
    asset = read(P / "asset_freeze.json")
    rows = lines(R / "task_results.jsonl")
    probes = lines(R / "prefix_probes.jsonl")
    stage = {}
    samples = []
    sessions = [
        read(f) for f in sorted((W / "system").glob("*.json")) if "label" in read(f)
    ]
    model = read(P / "model.lock.json")
    assert all(
        s["args"][3:] == model["argv"]
        and s["offloaded"] == s["total_layers"] == 37
        and s["defaults"] == model["defaults"]
        for s in sessions
    )
    folders = {
        "diagnostic_A": [],
        "diagnostic_B": [],
        "diagnostic_C": [],
        "generic": [],
        "historical": [],
        "preflight": [],
        "asset_tokenization": [],
        "probe": [],
    }
    for a in asset["arms"]:
        folders["eval_" + a] = []
    all_runs = {r["run"]: r for r in rows}
    for s in sessions:
        label = s["label"]
        if label in all_runs:
            phase = "eval_" + all_runs[label]["arm"]
            dest = W / "episodes" / label / "http"
        elif label.startswith("diagnostics-"):
            phase = "diagnostic_" + label[-1]
            dest = W / "diagnostics" / label.removeprefix("diagnostics-") / "http"
        elif label.startswith("proposals-"):
            c = label.removeprefix("proposals-")
            phase = "generic" if c.startswith("G") else "historical"
            dest = W / "proposals" / c / "http"
        elif label in ("preflight-tokenizer", "asset-tokenizer"):
            phase = (
                "preflight" if label.startswith("preflight") else "asset_tokenization"
            )
            dest = None
        elif "-probe-" in label:
            phase = "probe"
            dest = W / "probes" / label / "http"
        else:
            raise ValueError(label)
        folders[phase].append((s, dest))
        samples.extend(s["samples"])
    all_meta = {}
    strays = []
    for key, specs in folders.items():
        metas = []
        seen_folders = set()
        for s, dest in specs:
            if dest is None or dest in seen_folders:
                continue
            seen_folders.add(dest)
            for path in dest.glob("*.meta.json"):
                m = read(path)
                metas.append(m)
                assert path not in all_meta
                all_meta[path] = m
            strays.extend(
                str(p.stem).split(".")[0]
                for p in dest.glob("*.dispatch.json")
                if not p.with_name(p.name.replace(".dispatch.", ".meta.")).exists()
            )
        times = [s for s, _ in specs]
        stage[key] = dict(
            processes=len(times),
            confirmed=len(metas),
            inputs=sum(m["usage"]["prompt_tokens"] for m in metas),
            generation_tokens=sum(m["usage"]["completion_tokens"] for m in metas),
            cached=sum(m["timings"]["cache_n"] for m in metas),
            uncached=sum(m["timings"]["prompt_n"] for m in metas),
            http_s=sum(m["http_s"] for m in metas),
            prefill_s=sum(m["timings"]["prompt_ms"] for m in metas) / 1000,
            decode_s=sum(m["timings"]["predicted_ms"] for m in metas) / 1000,
            local_receipt_write_s=sum(
                m["request_and_dispatch_write_s"] + m["response_write_s"] for m in metas
            ),
            startup_s=sum(s["load_s"] for s in times),
            process_wall_sum_s=sum(
                seconds(s["start_utc"], s["end_utc"]) for s in times
            ),
            first_utc=min((s["start_utc"] for s in times), default=None),
            last_utc=max((s["end_utc"] for s in times), default=None),
            max_input=max((m["counted"] for m in metas), default=None),
            elapsed_span_s=seconds(
                min(s["start_utc"] for s in times), max(s["end_utc"] for s in times)
            )
            if times
            else 0,
        )
    total = lambda key: sum(d[key] for d in stage.values())
    t0 = min(r["start_utc"] for r in rows)
    t1 = max(r["end_utc"] for r in rows)
    save(
        R / "runtime_metrics.json",
        dict(
            stages=stage,
            formal=dict(
                first_utc=t0,
                last_utc=t1,
                wall_s=seconds(t0, t1),
                episode_wall_sum_s=sum(r["wall_s"] for r in rows),
                per_episode_wall_s=dist([r["wall_s"] for r in rows]),
                env_s=sum(r["env_s"] for r in rows),
                measured_write_s=sum(r["write_s"] for r in rows),
                initial_resets=24,
            ),
            source_preflight_s=read(P / "source_import.lock.json")["wall_s"],
            replay_wall_s=checked["wall_s"],
            analysis_wall_s=read(R / "analysis_stage.json")["wall_s"],
            scorer="official won/done/score returned within environment step, no separate scorer",
            sampled_gpu_peak_mib=max(v["vram_mib"] for v in samples),
            sampled_gpu_peak_c=max(v["gpu_temperature_c"] for v in samples),
            sampled_host_ram_peak_bytes=max(v["ram_used"] for v in samples),
            sampled_min_available_ram_bytes=min(v["ram_available"] for v in samples),
            sampled_generator_peak_rss=max(
                v.get("generator_rss_bytes", 0) for v in samples
            ),
            samples=len(samples),
            process_count=len(sessions),
            all_actual_offload_37=True,
            all_dispatches_confirmed=not strays,
            note="Phase spans may overlap across interleaved arms. Formal wall time is measured once. HTTP, decode/prefill, startup and writes are nested timings.",
        ),
    )
    assert all(m["remote_model_requests"] == 0 for m in all_meta.values())
    save(
        R / "cost_summary.json",
        dict(
            local_confirmed_calls=len(all_meta),
            diagnostic_calls=sum(stage["diagnostic_" + a]["confirmed"] for a in "ABC"),
            proposal_calls=stage["generic"]["confirmed"]
            + stage["historical"]["confirmed"],
            merge_calls=0,
            format_repair_calls=0,
            formal_calls=sum(stage["eval_" + a]["confirmed"] for a in asset["arms"]),
            formal_env_steps=sum(r["steps"] for r in rows),
            formal_decisions=sum(r["decisions"] for r in rows),
            probe_calls=stage["probe"]["confirmed"],
            probe_env_steps=sum(r["kind"] == "action" for r in probes),
            old_smoke_steps=55,
            reverified_source_responses=3701,
            historical_source_recollection=0,
            formal_replay_steps=checked["steps"],
            replay_model_calls=0,
            input_tokens=total("inputs"),
            generated_tokens=total("generation_tokens"),
            cached_tokens=total("cached"),
            uncached_tokens=total("uncached"),
            unconfirmed_dispatches=len(strays),
            remote_model_requests=0,
            judge_model_calls=0,
            remote_api_usd=0,
            purchased_compute_usd=0,
            local_energy_kwh=None,
            local_electricity_cost=None,
        ),
    )


if __name__ == "__main__":
    calculate()
