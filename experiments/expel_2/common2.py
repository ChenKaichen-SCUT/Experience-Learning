"""Storage and immutable inputs for the transfer experiment (portable verification uses stdlib)."""

import csv
import gzip
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "expel_1"))
from study import BASE_OUT as ZERO, OUT as ONE, filehash, game_task, jsonl, lines, packed, read, save, sha, write

OUT = HERE / "outputs"
WORK = ROOT / ".local/expel2"
START = "299e247a9fb023a404d4cd3deac32bc628d13d82"
COHORTS = {"U": "valid_unseen", "V": "valid_seen"}
ARMS = ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
RESOURCES = ("env_steps", "calls", "input_tokens", "output_tokens", "seconds")


def digest(value):
    return sha(packed(value))


def prior_files(cohort):
    if cohort == "V":
        return {name: ONE / "independent" / (name + ".jsonl") for name in ARMS}
    return dict(zip(ARMS, [ZERO / "eval_no_learning.jsonl", ZERO / "eval_insights_only.jsonl",
                           ONE / "eval_insights_p1.jsonl", ZERO / "eval_full_expel.jsonl",
                           ONE / "eval_full_p1.jsonl"], strict=True))


def prior_inputs(cohort):
    if cohort == "U":
        return (read(ZERO / "test_manifest.json")["games"], read(ZERO / "test_resets.json"),
                lines(ZERO / "retrieval_trace.jsonl"))
    return (read(ONE / "independent_manifest.json")["games"], read(ONE / "independent_resets.json"),
            lines(ONE / "independent_retrieval.jsonl"))


def sources():
    return {r["trajectory_id"]: r for r in lines(ZERO / "experience_pool.jsonl") if r["success"]}


def examples():
    docs = read(ZERO / "retrieval_catalog.json")["docs"]
    return {v["id"]: d["task"] + "\n" + v["trajectory"] for d in docs for v in d["trajectories"]}


def first_request(row):
    return (row["model_calls"] or row["refused_requests"])[0]["request"]


def outcome(row):
    last = row["trajectory"][-1]["environment"] if row["trajectory"] else row["initial"]
    assert row["success"] == last["won"]
    return {k: row[k] for k in ("success", "termination_reason", *RESOURCES)}


def configure_model():
    import model
    import games1

    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    model.WORK, model.OUT, games1.RUN = WORK, OUT, WORK
    return model


def fixed(path, value):
    if path.exists():
        assert read(path) == value, f"Frozen input changed: {path}"
    else:
        save(path, value)


def rows_csv(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write(path, stream.getvalue().encode())


def gzip_rows(path, rows):
    write(path, gzip.compress(b"".join(packed(row) + b"\n" for row in rows), mtime=0))


def read_gzip(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        return [json.loads(line) for line in f]


def relative(path):
    return path.relative_to(ROOT).as_posix()
