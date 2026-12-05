"""Prospective storage-only calibration. The original encoder, forward, pooling, dtype and search stay intact."""

import json
from pathlib import Path


def configure_storage():
    from tevatron.retriever.modeling.dense import DenseModel

    load = DenseModel.load.__func__

    def load_with_host_weights(cls, model_name_or_path, *args, **kwargs):
        if kwargs.get("device_map") != "auto":
            raise RuntimeError("Expected the calibrated FD2 automatic storage mapping")
        config = json.loads((Path(model_name_or_path) / "config.json").read_bytes())
        if config["model_type"] != "qwen3" or config["num_hidden_layers"] != 36:
            raise RuntimeError("Unexpected frozen Qwen embedding architecture")
        # A CUDA-resident final norm makes Accelerate execute host-stored weights
        # on CUDA. Pure CPU computation did not reproduce the historical scores.
        kwargs["device_map"] = {
            "embed_tokens": "cpu",
            "norm": 0,
            "rotary_emb": 0,
            **{f"layers.{i}": "cpu" for i in range(config["num_hidden_layers"])},
        }
        kwargs.pop("max_memory")
        return load(cls, model_name_or_path, *args, **kwargs)

    DenseModel.load = classmethod(load_with_host_weights)
