"""Record actual package, executable, source, environment and protocol identities."""

import importlib.metadata as metadata
import platform
import struct
import subprocess
import sys
import yaml

from expel_paths import (
    ARMS,
    BASE,
    CONTEXT,
    EMBED_REV,
    EXPEL,
    HERE,
    MPNET,
    OUT,
    ROOT,
    SEED,
    filehash,
    read,
    save,
    write,
)
import upstream as official
from alf0_env import Worker


def gguf_context():
    from alf0_model import WEIGHTS

    with WEIGHTS.open("rb") as source:
        assert source.read(4) == b"GGUF"
        version, _, entries = struct.unpack("<IQQ", source.read(20))
        assert version == 3

        def read_string():
            return source.read(struct.unpack("<Q", source.read(8))[0]).decode()

        for _ in range(entries):
            key = read_string()
            kind = struct.unpack("<I", source.read(4))[0]
            if kind == 8:
                read_string()
            elif kind == 4:
                value = struct.unpack("<I", source.read(4))[0]
                if key == "qwen3.context_length":
                    return value
            else:
                raise ValueError(
                    f"Unexpected prefix in pinned GGUF metadata: {key}, {kind}"
                )
    raise ValueError("Missing qwen3.context_length")


def grammar_smoke():
    original = read(ROOT / ".local/alf0/smoke/environment.json")
    rows = []
    with Worker("expel0-grammar-smoke") as worker:
        for ending in ["put alarmclock 1 in/on shelf 1", original["commands"][-1]]:
            assert worker.call("reset", case="smoke") == original["route"][0]
            for action, expected in zip(
                original["commands"][:-1], original["route"][1:-1], strict=True
            ):
                assert worker.call("step", command=action) == expected
            rows.append(
                dict(command=ending, result=worker.call("step", command=ending))
            )
    save(
        OUT / "grammar_smoke.json",
        dict(
            source="ALF0 training smoke, outside both experiment sets",
            prefix=original["commands"][:-1],
            results=rows,
        ),
    )


def machine_info():
    from expel_paths import sha
    from tokenizers import Tokenizer

    packages = {
        k: metadata.version(k)
        for k in (
            "numpy",
            "torch",
            "transformers",
            "sentence-transformers",
            "faiss-cpu",
            "scipy",
            "scikit-learn",
            "langchain-core",
            "tiktoken",
            "requests",
            "filelock",
            "pyyaml",
        )
    }
    reviewed = (
        "train.py",
        "insight_extraction.py",
        "eval.py",
        "agent/expel.py",
        "agent/react.py",
        "agent/reflect.py",
        "agent/base.py",
        "prompts/alfworld.py",
        "prompts/templates/human.py",
        "prompts/templates/system.py",
        "memory/episode.py",
        "memory/__init__.py",
        "models/llm.py",
        "models/__init__.py",
        "configs/agent/expel.yaml",
        "configs/benchmark/alfworld.yaml",
        "envs/alfworld/alfworld.py",
        "utils.py",
    )
    env_lock = read(ROOT / "protocol/alf1/environment.lock.json")
    freeze = OUT / "evaluation_freeze.json"
    code_commit = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", str(HERE / "evaluate.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    catalog = OUT / "retrieval_catalog.json"
    encoder_max = read(MPNET / "sentence_bert_config.json")["max_seq_length"]
    encoder = Tokenizer.from_file(str(MPNET / "tokenizer.json"))
    doc_lengths = (
        [
            len(encoder.encode(doc["task"].replace("\n", " ")).ids)
            for doc in read(catalog)["docs"]
        ]
        if catalog.exists()
        else []
    )
    save(
        OUT / "environment_info.json",
        dict(
            project_base_commit=BASE,
            experiment_code_commit=code_commit or None,
            expel_commit=EXPEL,
            official_source_sha256={p: sha(official.source(p)) for p in reviewed},
            host=platform.platform(),
            python=sys.version,
            host_packages=packages,
            gpu=subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,driver_version",
                    "--format=csv,noheader",
                ],
                text=True,
            ).strip(),
            environment=dict(
                version="alfworld 0.5.0",
                textworld="1.8.0",
                commit=env_lock["commit"],
                image=env_lock["image_id"],
                upstream_data_lock="protocol/alf1/data.lock.json",
                python="3.11.18",
            ),
            local_llm=read(OUT / "model_runtime.json")
            if (OUT / "model_runtime.json").exists()
            else None,
            llama_cpp_commit=read(ROOT / "protocol/alf1/model.lock.json")[
                "llama_commit"
            ],
            context_provenance=dict(
                gguf_qwen3_context_length=gguf_context(),
                backend_slot=CONTEXT,
                model_card_native=32768,
                model_card_yarn_extended=131072,
                yarn_enabled=False,
                model_card="https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/7c41481f57cb95916b40956ab2f0b139b296d974/README.md",
            ),
            embedding=dict(
                revision=EMBED_REV,
                max_sequence_length=encoder_max,
                max_catalog_tokens=max(doc_lengths, default=None),
                catalog_keys_over_native_limit=sum(
                    n > encoder_max for n in doc_lengths
                ),
                files={
                    p.relative_to(MPNET).as_posix(): filehash(p)
                    for p in sorted(MPNET.rglob("*"))
                    if p.is_file()
                },
            ),
            evaluation_freeze_sha256=filehash(freeze) if freeze.exists() else None,
        ),
    )
    config = dict(
        dataset="ALF1 core r1-r3",
        test_split="eligible valid_unseen",
        stage1="import sealed ALF1 receipts",
        folds="fixed external history, one extraction",
        expel_commit=EXPEL,
        project_base_commit=BASE,
        model="Qwen3-8B-Q4_K_M",
        thinking=False,
        greedy=True,
        seed=SEED,
        world_seed=1729,
        n_ctx=CONTEXT,
        max_new_tokens=-1,
        temperature=0,
        top_k=1,
        top_p=1,
        min_p=0,
        repeat_penalty=1,
        output_limit="EOS or the full 40960-token GGUF backend slot; actor also uses official newline stops",
        long_context_fallback=None,
        kv_cache="q4_0 K and V",
        max_num_rules=10,
        remove_strength_threshold=15,
        success_critique_num=8,
        embedding="sentence-transformers/all-mpnet-base-v2",
        embedding_revision=EMBED_REV,
        backend="FAISS IndexFlatL2",
        retriever="knn",
        fewshot_strategy="task_similarity",
        num_fewshots=2,
        buffer_retrieve_ratio=4,
        reranker="none",
        max_fewshot_tokens=None,
        actor_history_token_budget=None,
        critique_truncation=None,
        max_env_steps=20,
        attempts_per_game=1,
        arms=ARMS,
        test_time_learning=False,
    )
    write(
        OUT / "resolved_config.yaml",
        yaml.safe_dump(config, sort_keys=False, allow_unicode=True).encode(),
    )
