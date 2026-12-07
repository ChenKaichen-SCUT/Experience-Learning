"""Substantiate local costs with one physical send per confirmed generation."""

from collections import Counter, defaultdict
from alf3_common import ARMS, P, R, W, events, filehash, read, save
from analyze_alf0 import dist, seconds


def tally():
    if (R / "cost_summary.json").exists():
        return
    verify = read(R / "replay_verification.json")
    sessions = defaultdict(list)
    samples = []
    lock = read(P / "model.lock.json")
    for path in sorted((W / "system").glob("*.json")):
        rec = read(path)
        if "label" not in rec:
            continue
        assert (
            rec["args"][3:] == lock["argv"]
            and rec["defaults"] == lock["defaults"]
            and rec["offloaded"] == rec["total_layers"] == 37
        )
        sessions[rec["label"]].append(rec)
        samples.extend(rec["samples"])
    total = Counter()
    rows = []
    pub = []
    for root, phase in ((W / "episodes", "formal"), (W / "probes", "probe")):
        for path in sorted(root.glob("*/result.json")):
            r = read(path)
            folder = path.parent
            run = r["run"]
            arm = r["arm"]
            ts = sessions[run]
            es = events(folder)
            ys = []
            st = Counter()
            unknown = 0
            for mark in sorted((folder / "http").glob("*.dispatch.json")):
                ident = mark.name.split(".")[0]
                meta = folder / "http" / (ident + ".meta.json")
                if not meta.is_file():
                    unknown += 1
                    continue
                m = read(meta)
                respfile = folder / "http" / (ident + ".response.json")
                assert (
                    m["request_sha256"] == read(mark)["request_sha256"]
                    and m["response_sha256"] == filehash(respfile)
                    and not m["remote_model_requests"]
                )
                e = next(q for q in es if q["id"] == ident)
                assert (
                    m["response_sha256"] == e["response_sha256"]
                    and read(folder / "http" / (ident + ".request.json"))["seed"]
                    == e["seed"]["actual"]
                )
                ys.append(m)
                pub.append(
                    dict(
                        run=run,
                        d=e["decision"],
                        arm=arm,
                        phase=phase,
                        dispatch=filehash(mark),
                        request=m["request_sha256"],
                        response=m["response_sha256"],
                        counted=m["counted"],
                        input_tokens=m["usage"]["prompt_tokens"],
                        output_tokens=m["usage"]["completion_tokens"],
                        cached=m["timings"]["cache_n"],
                        uncached=m["timings"]["prompt_n"],
                        seed=e["seed"]["actual"],
                        remote=0,
                    )
                )
            assert (
                len(ys) == len(es) == len(list((folder / "http").glob("*.meta.json")))
            )
            st.update(
                calls=len(ys),
                steps=sum(q["kind"] == "action" for q in es),
                input_tokens=sum(m["usage"]["prompt_tokens"] for m in ys),
                output_tokens=sum(m["usage"]["completion_tokens"] for m in ys),
                cached=sum(m["timings"]["cache_n"] for m in ys),
                uncached=sum(m["timings"]["prompt_n"] for m in ys),
                state_tokens=sum(q["state_tokens"] for q in es),
                state_prepare_and_snapshot_s=sum(
                    q["state_prepare_write_s"] for q in es
                ),
                state_tokenizer_s=sum(q["state_tokenize_s"] for q in es),
                model_load_s=sum(t["load_s"] for t in ts),
                http_s=sum(m["http_s"] for m in ys),
                prefill_s=sum(m["timings"]["prompt_ms"] for m in ys) / 1000,
                decode_s=sum(m["timings"]["predicted_ms"] for m in ys) / 1000,
                env_step_s=sum(q["env_s"] for q in es),
                measured_request_response_write_s=sum(
                    m["request_and_dispatch_write_s"] + m["response_write_s"]
                    for m in ys
                ),
                measured_event_write_s=sum(
                    read(folder / (q["id"] + ".write.json"))["seconds"] for q in es
                ),
                unconfirmed_model_dispatch=unknown,
                local_processes=len(ts),
            )
            rows.append(
                dict(
                    phase=phase,
                    run=run,
                    arm=arm,
                    first_utc=r["start_utc"],
                    last_utc=r["end_utc"],
                    wall_s=seconds(r["start_utc"], r["end_utc"]),
                    max_input=max(m["counted"] for m in ys),
                    max_state_tokens=max(q["state_tokens"] for q in es),
                    sums=dict(st),
                )
            )
            total.update(st)
    from alf3_common import jsonl

    jsonl(R / "generation_receipts.redacted.jsonl", pub)

    def aggregate(xs):
        count = Counter()
        for row in xs:
            count.update(row["sums"])
        first = min(r["first_utc"] for r in xs)
        last = max(r["last_utc"] for r in xs)
        return dict(
            utc_range=[first, last],
            wall_span_s=seconds(first, last),
            n_runs=len(xs),
            per_run_wall_s=dist([r["wall_s"] for r in xs]),
            episode_wall_sum_s=sum(r["wall_s"] for r in xs),
            max_input=max(r["max_input"] for r in xs),
            max_state_tokens=max(r["max_state_tokens"] for r in xs),
            sums=dict(count),
        )

    stages = {
        p: aggregate([r for r in rows if r["phase"] == p]) for p in ("formal", "probe")
    }
    source = read(P / "sources.lock.json")
    old_state = read(R / "state_audit.json")
    save(
        R / "runtime_metrics.json",
        dict(
            stages=stages,
            formal_by_arm={
                a: aggregate(
                    [r for r in rows if r["phase"] == "formal" and r["arm"] == a]
                )
                for a in ARMS
            },
            per_run=rows,
            source_attest_and_old_smoke_s=source["wall_s"],
            selection_wall_s=read(P / "exposure_audit.json")["wall_s"],
            state_preflight_s=old_state["wall_s"],
            analysis_wall_s=read(R / "analysis_stage.json")["wall_s"],
            independent_replay_wall_s=verify["wall_s"],
            samplings=len(samples),
            peak_vram_mib=max(s["vram_mib"] for s in samples),
            peak_temperature_c=max(s["gpu_temperature_c"] for s in samples),
            host_ram_used_peak_bytes=max(s["ram_used"] for s in samples),
            min_available_ram_bytes=min(s["ram_available"] for s in samples),
            generator_rss_peak_bytes=max(
                s.get("generator_rss_bytes", 0) for s in samples
            ),
            max_gpu_pct=max(s["gpu_pct"] for s in samples),
            actual_offload=[37, 37],
            all_telemetry_processes=sum(map(len, sessions.values())),
            owned_fault_records=len(list((W / "faults").glob("*.json"))),
            note="Arm spans overlap in a rotated single-slot queue. Formal wall time starts at first actor and ends at last termination; separate custodian reset seal precedes those actors. HTTP contains prefill/decode; measured writes are not a complete time decomposition.",
        ),
    )
    check = verify["totals"]
    assert (
        total["unconfirmed_model_dispatch"] == 0
        and stages["probe"]["sums"]["calls"] == 16
    )
    for p in stages:
        assert (
            stages[p]["sums"]["calls"] == check[p]["decisions"]
            and stages[p]["sums"]["steps"] == check[p]["steps"]
        )
    save(
        R / "cost_summary.json",
        dict(
            local_confirmed_calls=total["calls"],
            probe_calls=16,
            formal_calls=stages["formal"]["sums"]["calls"],
            formal_steps=check["formal"]["steps"],
            probe_steps=check["probe"]["steps"],
            diagnostic_prefix_replay_steps_before_generation=check["probe"][
                "replayed_prefix_steps"
            ],
            A3_replayed_prior_steps=check["probe"]["replayed_prefix_steps"],
            A3_replayed_new_actions=check["formal"]["steps"] + check["probe"]["steps"],
            old_smoke_steps=55,
            source_history_recollection=0,
            old_prefixes_reconstructed=6791,
            input_tokens=total["input_tokens"],
            output_tokens=total["output_tokens"],
            cached_tokens=total["cached"],
            uncached_tokens=total["uncached"],
            standalone_state_tokens=total["state_tokens"],
            unconfirmed_dispatches=total["unconfirmed_model_dispatch"],
            replay_model_calls=0,
            new_experience_generations=0,
            judge_model_calls=0,
            smoke_model_calls=0,
            remote_model_requests=0,
            remote_api_usd=0,
            purchased_compute_usd=0,
            local_energy_kwh=None,
            local_electricity_cost=None,
        ),
    )


if __name__ == "__main__":
    tally()
