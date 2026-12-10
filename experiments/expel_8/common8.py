"""Shared offline storage, constants and process-level input boundaries."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD = ROOT / "experiments/expel_7"
sys.path.insert(1, str(OLD))
import common7 as c7
from common7 import pack, sha, tag, fh, raw, put, get, lines, gzrows, csvout, csvrows

OLDOUT = OLD / "outputs"
assert c7.OUT == OLDOUT
OUT = Path(os.environ.get("EXPEL8_OUT", HERE / "outputs")).resolve()
BASE = "55c97fa57e674375f5d7d40b513af867ed719dfe"
TAG = "expel-7-action-effect-v1"
REMOTE = "https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
SPLITS = ("UV_N", "U_V", "V_U")
HEADS = ("V", "V_no_effect", "V_other")
METHODS = ("E", "V", "J")

def digest_files(folder, files):
    return {k: fh(folder / k) for k in sorted(files)}

def validate(folder, hashes):
    for k, v in hashes.items():
        if fh(folder / k) != v:
            raise ValueError("Artifact checksum mismatch: " + str(folder / k))

def guard(split, stage):
    """Deny every project data file except an explicit allowlist, also from alternative roots."""
    assert split in SPLITS and stage in ("fit", "predict")
    train, test = split.split("_")
    old = ["embeddings/inputs/", "models/" + split + "/M2/parameters.npz",
           "features/" + test + ".jsonl.gz"] if stage == "predict" else [
           "embeddings/inputs/", "models/" + split + "/M2/parameters.npz",
           "models/" + split + "/M2/fit.json", *["features/" + c + ".jsonl.gz" for c in train]]
    own = ["checkpoint_manifest.json", "value_split_manifest.json", "training_freeze.json"]
    if stage == "fit":
        own += ["training/" + split + ".jsonl.gz", "models/" + split + "/"]
    else:
        old += ["predictions/" + split + "/forecasts.jsonl.gz"]
        own += ["value_model_manifest.json", "models/" + split + "/parameters.npz",
                "models/" + split + "/support.json", "predictions/" + split + "/"]
    opened = set()
    def audit(event, args):
        if event != "open" or not isinstance(args[0], (str, bytes)):
            return
        p = Path(os.path.abspath(os.fsdecode(args[0])))
        for folder, keys, prefix in ((OUT, own, "E8/"), (OLDOUT, old, "E7/")):
            if p.is_relative_to(folder):
                s = p.relative_to(folder).as_posix()
                if not any(s.startswith(k) if k.endswith("/") else s == k for k in keys):
                    raise PermissionError(f"{stage} cannot open {prefix}{s}")
                opened.add(prefix + s)
                return
        if p.is_relative_to(ROOT) and ("outputs" in p.parts or ".local" in p.parts or ".git" in p.parts):
            raise PermissionError(f"{stage} cannot open historical data {p}")
    sys.addaudithook(audit)
    return opened
