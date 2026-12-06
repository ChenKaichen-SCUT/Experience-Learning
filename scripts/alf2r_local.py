"""One frozen loopback generator. Isolated processes, immutable confirmations and no resampling."""

import time
from contextlib import contextmanager
from alf0_common import seed
from alf0_model import ALIAS, SAMPLING, Technical, generate, post
from alf2r_common import P, R, W, digest, filehash, read, save
from alf2r_server import server


def prompt(name):
    return (P / "prompts" / (name + ".txt")).read_text(encoding="utf8")


def turn_seed(ns):
    return seed("ALF2-R-v1|" + ns)


def count(wire):
    return post(
        "/v1/chat/completions/input_tokens",
        dict(model=ALIAS, messages=wire, **SAMPLING),
    )["input_tokens"]


def tokens(s):
    return (
        len(post("/tokenize", dict(content=s, add_special=False))["tokens"]) if s else 0
    )


@contextmanager
def serving(label):
    m = read(P / "model.lock.json")
    with server(label, m["layers"], m["context"]) as cfg:
        assert (
            cfg["args"][3:] == m["argv"]
            and cfg["defaults"] == m["defaults"]
            and cfg["offloaded"] == 37
        )
        yield


def draw(stage, label, ns, wire):
    folder = W / stage / label
    sf = folder / "confirmation.json"
    if sf.exists():
        rec = read(sf)
        assert rec["wire"] == digest(wire) and rec["seed"] == turn_seed(ns)
        return rec
    t = time.perf_counter()
    with serving(stage + "-" + label):
        try:
            data, m = generate(
                folder / "http", "call", wire, turn_seed(ns)["actual"], 16384
            )
        except Technical as err:
            rec = dict(
                label=label,
                status="technical_unknown",
                fault=str(err),
                wire=digest(wire),
                seed=turn_seed(ns),
                seconds=time.perf_counter() - t,
            )
        else:
            rec = dict(
                label=label,
                status="confirmed",
                wire=digest(wire),
                seed=turn_seed(ns),
                ordinary=data["choices"][0]["message"]["content"],
                meta_file_sha256=filehash(folder / "http/call.meta.json"),
                seconds=time.perf_counter() - t,
            )
    save(sf, rec)
    return rec
