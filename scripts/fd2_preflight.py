"""Check corpus, original flat index and historical snippet serialization without issuing queries."""

import hashlib
import os
import pickle
import sys
from importlib.metadata import version

from common import dump, read, sha
from fd2_control import FD, PROTO, remaining, stamp
from fd2_store import Corpus


def run():
    started = stamp()
    if remaining(True) <= 0:
        raise TimeoutError("Original setup window closed")
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    sys.path.insert(0, str(FD / "tevatron/src"))
    sys.path.append(str(FD / "extras"))
    from tevatron.retriever.searcher import FaissFlatSearcher
    from transformers import AutoTokenizer

    corpus = Corpus(FD / "data/corpus/data")
    idx = None
    ids = set()
    shards = []
    for item in read(PROTO / "sources.lock.json")["files"]:
        if item["group"] != "index":
            continue
        p = FD / "data/index" / item["relative"]
        with p.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                raise ValueError("Official shard digest mismatch")
            stream.seek(0)
            vectors, names = pickle.load(stream)
        if vectors.shape[0] != len(names):
            raise ValueError("Index and lookup lengths differ")
        unique = set(map(str, names))
        if len(unique) != len(names) or ids & unique:
            raise ValueError("Duplicate indexed ID")
        ids.update(unique)
        if idx is None:
            idx = FaissFlatSearcher(vectors)
        idx.add(vectors)
        shards.append({"rows": len(names), "stored_dtype": str(vectors.dtype)})
        del vectors
    covered = ids == set(corpus.locations)
    if not covered or idx.index.ntotal != len(corpus.locations):
        raise ValueError("Index does not cover corpus")
    # Use only IDs already present in two archived returns. This does not exercise ranking.
    tok = AutoTokenizer.from_pretrained(FD / "data/tokenizer", local_files_only=True)
    fixtures = []
    distinct = set()
    for src in read(PROTO / "local_plan.json")["calibration"][:2]:
        trace = read(FD.parent / "fd1/timelines" / (src["run"] + ".json"))
        call = trace["calls"][src["step"] - 1]
        matched = 0
        for doc in call["docs"]:
            distinct.add(str(doc["docid"]))
            text = corpus.get(doc["docid"])
            tokens = tok.encode(text, add_special_tokens=False)
            window = (
                tok.decode(tokens[:512], skip_special_tokens=True)
                if len(tokens) > 512
                else text
            )
            matched += sha(window.encode()) == doc["window_sha256"]
        fixtures.append(
            {
                "source": src,
                "positions": len(call["docs"]),
                "equal_visible_windows": matched,
            }
        )
    if remaining(True) <= 0:
        raise TimeoutError("Preflight over deadline")
    result = {
        "started_utc": started,
        "finished_utc": stamp(),
        "index_rows": idx.index.ntotal,
        "corpus_rows": len(corpus.locations),
        "lookup_id_sets_equal": covered,
        "duplicate_ids": 0,
        "index_type": type(idx.index).__name__,
        "dimension": idx.index.d,
        "faiss_device": "CPU",
        "shards": shards,
        "fixtures": fixtures,
        "distinct_known_ids": len(distinct),
        "method": "historical_docid_lookup_only",
        "query_encoder_used": False,
        "search_calls": 0,
        "packages": {
            p: version(p)
            for p in (
                "faiss-cpu",
                "pyarrow",
                "transformers",
                "numpy",
                "fastmcp",
                "mcp",
                "pydantic",
                "accelerate",
            )
        },
    }
    dump(FD / "system/artifact_preflight.json", result)
    print(result)


if __name__ == "__main__":
    run()
