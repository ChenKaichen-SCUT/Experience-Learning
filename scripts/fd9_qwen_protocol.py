"""Freeze the migrated method and measured local deployment before formal reflection."""

from fd9_qwen_common import (
    BASE,
    CP,
    ORIGINAL,
    P,
    ROOT,
    WORK,
    dump,
    filehash,
    read,
    slots,
    utc,
)

CODE = (
    "fd9_qwen.py",
    "fd9_qwen_actor.py",
    "fd9_qwen_common.py",
    "fd9_qwen_context.py",
    "fd9_qwen_model.py",
    "fd9_qwen_retrieval.py",
    "fd9_qwen_placement.py",
    "fd9_qwen_learn.py",
    "fd9_qwen_score.py",
    "fd9_qwen_schemas.py",
    "fd9_qwen_protocol.py",
    "fd9_qwen_analysis.py",
)
COMPARISONS = (("L-T", "K"), ("L-T", "F"), ("F", "K"), ("K", "N"), ("L-T", "N"))


def negative_tests():
    import socket
    import fd7_control
    from fd9_qwen_model import endpoint

    functions = {
        "external_dns_before_resolution": lambda: socket.getaddrinfo(
            "not-permitted.invalid", 443
        ),
        "local_forward_proxy": lambda: socket.create_connection(("127.0.0.1", 7897)),
        "foreign_http_destination": lambda: endpoint(
            "https://not-permitted.invalid/test"
        ),
        "old_transport": lambda: fd7_control.call("forbidden", "probe", {}),
        "old_account": lambda: fd7_control.account(None),
        "old_session": fd7_control.session,
    }
    result = {}
    for name, f in functions.items():
        try:
            f()
        except PermissionError:
            result[name] = True
        else:
            raise ValueError("Failed local isolation for " + name)
    return result


def freeze(label, cfg):
    from fd9_qwen_score import CALIBRATION

    f = WORK / "system" / ("fixture-" + label + ".json")
    assert read(f)["passed"]
    assert read(WORK / "system" / ("actor-wiring-" + label + ".json"))[
        "matched_tool_bytes"
    ]
    assert read(WORK / "system/pages.json")[0]["exact_wire"]
    long_input = read(WORK / "system" / ("window-" + label + ".json"))
    assert long_input["visible_end_marker"] and long_input["finish_reason"] == "stop"
    proj = read(WORK / "system" / ("context-probe-" + label + ".json"))
    assert proj["all_reply_ids_preserved"] and proj["newest_batch_identical"]
    if cfg.get("retrieval_mode") == "host_weights":
        assert any(
            read(x)["all_exact"]
            for x in (WORK / "system").glob("retrieval-host-weights-*.json")
        )
        assert all(
            x["exact"]
            for x in read(WORK / "system" / ("retrieval-boundaries-" + label + ".json"))
        )
    s = [read(WORK / "system" / f"schedule-{label}-{n}.json") for n in (1, 2)]
    width = min(s, key=lambda r: r["seconds"])["width"]
    eng = negative_tests()
    ins = read(WORK / "system/installation.json")
    srv = sorted((WORK / "system").glob("suite-" + label + "-*.json"))[-1]
    actual = read(srv)
    assert actual["config"] == cfg
    dump(
        P / "model.lock.json",
        {
            "model": ins,
            "template_sha256": actual["template_sha256"],
            "config": cfg,
            "model_alias": actual["model_alias"],
            "n_ctx_per_slot": actual["actual_slot_context"],
            "transformer_placement": "CUDA FP16 forward, host-stored decoder weights"
            if cfg.get("retrieval_mode") == "host_weights"
            else "original FD2 device map",
            "retriever_model": "Qwen3-Embedding-8B",
            "retriever_batch": 1,
            "inference_slots": 1,
            "task_pipeline": width,
            "shared_accelerator_mutex": True,
            "sampling": {
                "temperature": 0.6,
                "top_p": 0.95,
                "top_k": 20,
                "min_p": 0,
                "enable_thinking": True,
            },
            "backend": "llama.cpp loopback",
            "seed_derivation": "first 32 SHA256 bits of FD9-Qwen-v1|logical ID modulo 2147483647",
            "remote_inference": "forbidden for all roles",
            "schedule_wall_s": {str(x["width"]): x["seconds"] for x in s},
            "matched_schedule_outputs": all(
                s[0]["calls"][k]["hash"] == s[1]["calls"][k]["hash"]
                for k in s[0]["calls"]
            ),
        },
    )
    dump(
        P / "context_policy.json",
        {
            "tokenizer": "local server full /v1/chat/completions/input_tokens with Qwen Jinja template and actual schemas, /tokenize for plain text",
            "context_per_slot": cfg["context"],
            "minimum_generation_space": cfg["minimum_output_space"],
            "actual_max_tokens": "context minus actual template input minus one boundary token",
            "automatic_shift": False,
            "actor_projection": "Full ordinary history first. On actual capacity pressure shorten oldest complete tool batches, never the latest, preserve all source IDs, ranks, pages, tool arguments and paired reply IDs; first 96 Unicode code points of each returned document fragment. Older ordinary assistant text is shortened last. Full original events retained privately.",
            "physical_failure": "One ordinary no-tool terminal attempt using only legally fitting evidence; otherwise context unknown. Never use hidden thought or silently truncate.",
            "trace_review": "First count complete original packet. If too long, pair-local exact-text deduplication, chronological whole-batch chunks, all chunks required; only exact corroborated excerpts reach the final local reviewer alongside event index and actual scores.",
            "grading": "Complete own observations or chronological turn batches; all chunks reviewed, quotes verified on returned text and original source. Final-context visibility recorded separately.",
            "verified_source_tokens_before": proj["policy_check"]["original_tokens"],
            "verified_source_tokens_after": proj["policy_check"]["actual_tokens"],
            "complete_protocol_pairs": True,
        },
    )
    source_import = P / "source_import.lock.json"
    orig = read(ORIGINAL / "plan.json")
    dates = P / "plan.json"
    stamp = read(dates)["utc"] if dates.exists() else utc()
    return dump(
        dates,
        {
            "utc": stamp,
            "study": "FD9-Qwen cross-model textual experience transfer",
            "previous": BASE,
            "checkpoint_manifest": filehash(CP / "manifest.json"),
            "source_import_sha256": filehash(source_import),
            "source_actor": "historical DeepSeek",
            "source_reviews": "seven original compare and six admitted original reflect, no rescoring of the 90",
            "new_learners": "qwen-reflect-S21-r1 and local Qwen curator, fixed original stage order and edit rules",
            "model_lock_sha256": filehash(P / "model.lock.json"),
            "context_policy_sha256": filehash(P / "context_policy.json"),
            "source_plan_sha256": filehash(ORIGINAL / "plan.json"),
            "slots": slots(),
            "primary": "L-T minus K",
            "comparisons": list(COMPARISONS),
            "frozen_code": {n: filehash(ROOT / "scripts" / n) for n in CODE},
            "tool_ops": orig["operations"],
            "decisions": orig["decisions"],
            "terminal": 1,
            "new_remote_requests": 0,
            "new_remote_api_cost": 0,
            "original_fee_separate": 3.35603517,
            "bootstrap_seed": 906,
            "bootstrap_draws": 10000,
            "recovery": "Response bytes and metadata committed atomically. One identical-ID recomputation allowed only before durable local receipt. No outcome-based retries.",
            "json_recovery": "One local format-only correction of a complete malformed response; physical truncation and unrecoverable format errors stay unknown.",
            "blind_scoring": "Separate final answers seal before gold. Deterministic exact comparison or official BCP prompt to local judge; independent quote-checked field/relations reviewer does not see actor answer or arm.",
            "calibration": list(CALIBRATION),
            "data_release": "Archived encrypted manifest opened by custodian only, original assigned task and arm order. All 96 first answers sealed before validation reference release.",
            "inspect_cases": "All discordants in L-T/K and L-T/F, plus first four original aliases in each common-correct/common-wrong stratum. Count original field opportunities and terminal projection.",
            "interpretation": "At least two different field-supported rescues with traceable corresponding behavior are an exploratory transfer signal; no same-prefix causal claim.",
            "negative_network_probes": eng,
        },
    )


def check():
    v = read(P / "plan.json")
    assert v["previous"] == BASE and all(
        filehash(ROOT / "scripts" / n) == h for n, h in v["frozen_code"].items()
    )
    assert v["model_lock_sha256"] == filehash(P / "model.lock.json") and v[
        "context_policy_sha256"
    ] == filehash(P / "context_policy.json")
    assert v["source_import_sha256"] == filehash(P / "source_import.lock.json")
    return read(P / "model.lock.json")
