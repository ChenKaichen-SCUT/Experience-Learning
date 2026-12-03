"""Read only requested corpus rows from the pinned Parquet shards; retain original text."""

import json
import os
from functools import lru_cache
from pathlib import Path

import pyarrow.parquet as pq


class Corpus:
    def __init__(self, folder):
        self.files = [pq.ParquetFile(f) for f in sorted(Path(folder).glob("*.parquet"))]
        if len(self.files) != 7:
            raise ValueError("Expected seven verified corpus shards")
        self.locations = {}
        for i, shard in enumerate(self.files):
            for g in range(shard.num_row_groups):
                ids = shard.read_row_group(g, columns=["docid"]).column(0).to_pylist()
                for n, docid in enumerate(ids):
                    key = str(docid)
                    if key in self.locations:
                        raise ValueError("Duplicate corpus document")
                    self.locations[key] = (i, g, n)

    @lru_cache(maxsize=3)
    def texts(self, i, g):
        return self.files[i].read_row_group(g, columns=["text"]).column(0)

    def get(self, docid, default=None):
        position = self.locations.get(str(docid))
        if position is None:
            return default
        i, g, n = position
        return self.texts(i, g)[n].as_py()


def register_corpus(searcher, folder):
    from datetime import UTC, datetime

    import faiss
    import torch

    store = Corpus(folder)
    ids = [str(i) for i in searcher.lookup]
    if len(set(ids)) != len(ids) or set(ids) != set(store.locations):
        raise ValueError("FAISS/corpus coverage mismatch")
    searcher.docid_to_text = store
    from collections import Counter

    data = {
        "loaded_utc": datetime.now(UTC).isoformat(),
        "corpus_rows": len(store.locations),
        "unique_document_ids": len(store.locations),
        "index_rows": int(searcher.retriever.index.ntotal),
        "dimension": int(searcher.retriever.index.d),
        "coverage_equal": True,
        "index_type": type(searcher.retriever.index).__name__,
        "faiss_device": "CPU",
        "torch": str(torch.__version__),
        "cuda": torch.version.cuda,
        "faiss": faiss.__version__,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "model_placement": dict(
            Counter(
                str(v)
                for v in getattr(searcher.model.encoder, "hf_device_map", {}).values()
            )
        ),
        "model_dtype": str(next(searcher.model.parameters()).dtype),
    }
    Path(os.environ["FD2_SERVICE_INFO"]).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )
