"""Read physical KV dimensions from the installed GGUF and compare extra allocation to live headroom."""

import struct

from fd9_qwen_common import WORK, dump, utc
from fd9_qwen_model import MODEL
from fd9_qwen_retrieval import watch_sample
from fd9_qwen_telemetry import commit_available


def metadata():
    fixed = {
        0: "B",
        1: "b",
        2: "H",
        3: "h",
        4: "I",
        5: "i",
        6: "f",
        7: "?",
        10: "Q",
        11: "q",
        12: "d",
    }
    keys = (
        "general.architecture",
        "qwen3.block_count",
        "qwen3.embedding_length",
        "qwen3.attention.head_count",
        "qwen3.attention.head_count_kv",
        "qwen3.attention.key_length",
        "qwen3.attention.value_length",
    )
    with MODEL.open("rb") as f:

        def num(fmt):
            return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]

        def string():
            return f.read(num("Q")).decode()

        def val(t):
            if t in fixed:
                return num(fixed[t])
            if t == 8:
                return string()
            if t == 9:
                sub = num("I")
                n = num("Q")
                if sub in fixed:
                    f.seek(n * struct.calcsize("<" + fixed[sub]), 1)
                else:
                    for _ in range(n):
                        val(sub)
                return None
            raise ValueError("Unknown GGUF type")

        assert f.read(4) == b"GGUF" and num("I") == 3
        num("Q")
        fields = num("Q")
        out = {}
        for _ in range(fields):
            k = string()
            t = num("I")
            if k.startswith("tokenizer.") and len(out) >= 5:
                break
            value = val(t)
            if k in keys:
                out[k] = value
        return out


def measure():
    m = metadata()
    d = m["qwen3.embedding_length"] // m["qwen3.attention.head_count"]
    dims = m.get("qwen3.attention.key_length", d) + m.get(
        "qwen3.attention.value_length", d
    )
    extra = (
        (65536 - 32768)
        * m["qwen3.block_count"]
        * m["qwen3.attention.head_count_kv"]
        * dims
        * 34
        // 32
    )
    r = {
        "utc": utc(),
        "model_metadata": m,
        "resident_context": 32768,
        "candidate_context": 65536,
        "q8_0_bytes_per_32_scalars": 34,
        "additional_q8_KV_bytes_only": extra,
        "available_system_commit": commit_available(),
        "sample": watch_sample(),
        "note": "Incremental physical KV size from GGUF dimensions. Other buffers and processes have additional requirements.",
    }
    dump(WORK / "system/expansion-headroom.json", r)
    return r
