"""Select the independent cohort and query the immutable ExpeL-0 FAISS indexes."""

import gzip
import subprocess
from study import (
    BASE_CODE,
    BASE_OUT,
    OUT,
    ROOT,
    RUN,
    filehash,
    game_task,
    jsonl,
    lines,
    packed,
    read,
    save,
    sha,
    write,
)
from expel_paths import DATA, MPNET
from environment import UnseenWorker
from data import identity, static_matches
import upstream as off

IDENTITIES = (
    "path",
    "game_id",
    "game_sha256",
    "initial_sha256",
    "metadata_sha256",
    "initial_goal_fingerprint",
)


def worker_for(split, label):
    import environment

    environment.WORK = RUN
    RUN.mkdir(parents=True, exist_ok=True)
    worker = UnseenWorker("expel1-" + label)
    if split == "valid_unseen":
        return worker
    assert split == "valid_seen"
    src = (BASE_CODE / "world_worker.py").read_bytes()
    for before, after in [
        (b"/data/json_2.1.1/valid_unseen", b"/data/json_2.1.1/valid_seen"),
        (b"eval_out_of_distribution", b"eval_in_distribution"),
    ]:
        assert src.count(before) == 1
        src = src.replace(before, after)
    host = RUN / "seen_worker.py"
    write(host, src)
    i = next(i for i, x in enumerate(worker.args) if "target=/worker.py" in x)
    worker.args[i] = f"type=bind,source={host},target=/worker.py,readonly"
    return worker


def semantic_room(row, task):
    return (task.splitlines()[0], row["path"].split("/")[0].rsplit("-", 1)[0].lower())


def historic_exposures():
    old = read(BASE_OUT / "test_manifest.json")
    observed = {}
    # Prior phase manifests cover ALF0–ALF3, including ALF2-R replay of C games.
    for phase in ("alf0", "alf1", "alf2_r", "alf3"):
        for f in (ROOT / ".local" / phase).rglob("reset.json"):
            r = read(f)
            observed.setdefault(r["game_id"], game_task(r))
            assert observed[r["game_id"]] == game_task(r)
    smoke = read(ROOT / ".local/alf0/smoke/environment.json")["route"][0]
    observed[smoke["game_id"]] = game_task(smoke)
    historic = []
    for r in old["prior_identities"]:
        historic.append(dict(r, known_task=observed[r["game_id"]]))
    historic.extend(
        dict(r, source="expel0", alias=r["task_id"], known_task=r["official_task"])
        for r in old["games"]
    )
    return historic


def manifest():
    image = subprocess.check_output(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            "local/alf0-text:aaba687",
        ],
        text=True,
    ).strip()
    assert image == read(ROOT / "protocol/alf1/environment.lock.json")["image_id"]
    prior = historic_exposures()
    split = "valid_seen"
    base = DATA / split
    files = sorted(
        base.rglob("game.tw-pddl"), key=lambda p: p.relative_to(base).as_posix()
    )
    seen, excluded, resets = [], [], {}
    with worker_for(split, "cohort") as w:
        for i, f in enumerate(files, 1):
            rel = f.relative_to(base).as_posix()
            tid = f"V{i:03}"
            if "movable" in rel or "Sliced" in rel or not read(f)["solvable"]:
                excluded.append(
                    dict(
                        task_id=tid,
                        path=rel,
                        reasons=["outside frozen benchmark eligibility"],
                    )
                )
                continue
            row = dict(
                task_id=tid,
                path=rel,
                task_type=off.utils.get_env_name_from_gamefile(rel),
                **identity(split, rel),
            )
            cp = RUN / "candidate_resets" / (tid + ".json")
            if cp.exists():
                saved = read(cp)
                assert saved["game_sha256"] == row["game_sha256"]
                reset = saved["reset"]
            else:
                reset = w.reset(row)
                save(cp, dict(game_sha256=row["game_sha256"], reset=reset))
            assert reset["game_id"] == row["game_id"] and not reset["won"]
            task = game_task(reset)
            row["official_task"] = task
            row["visible_sha256"] = sha(task.encode())
            refs = []
            for prev in prior:
                hits = [k for k in IDENTITIES if prev[k] == row[k]]
                if prev["known_task"] == task:
                    hits.append("same_visible_text")
                if semantic_room(prev, prev["known_task"]) == semantic_room(row, task):
                    hits.append("same_visible_room_and_semantic_goal")
                if hits:
                    refs.append(
                        dict(source=prev["source"], id=prev["alias"], matches=hits)
                    )
            for prev in seen:
                hits = [k for k in IDENTITIES if prev[k] == row[k]]
                if hits:
                    refs.append(
                        dict(
                            source="same_split_instance",
                            id=prev["task_id"],
                            matches=hits,
                        )
                    )
            static = static_matches(
                task, read(f.with_name("traj_data.json")), row["task_type"]
            )
            if refs or static:
                excluded.append(dict(**row, prior_matches=refs, static_matches=static))
                continue
            seen.append(row)
            resets[tid] = dict(
                observation=reset["observation"], reset_sha256=sha(packed(reset))
            )
    assert seen and set(r["task_type"] for r in seen) == set(off.alf.PREFIXES)
    save(OUT / "independent_resets.json", resets)
    save(
        OUT / "independent_manifest.json",
        dict(
            split=split,
            official_distribution="seen environments, new held-out game instances",
            ordering="relative POSIX path ascending",
            candidate_files=len(files),
            historic_game_count=len(prior),
            historical_exposure_ids=[
                dict(
                    source=r["source"],
                    id=r["alias"],
                    game_id=r["game_id"],
                    visible_sha256=sha(r["known_task"].encode()),
                )
                for r in prior
            ],
            exclusions=excluded,
            cluster_key="sha256 of full visible initial query including room and task",
            games=seen,
            worker_sha256=filehash(RUN / "seen_worker.py"),
        ),
    )


def locked_queries():
    import faiss
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer

    cat = read(BASE_OUT / "retrieval_catalog.json")
    docs = cat["docs"]
    for filename, digest in read(BASE_OUT / "environment_info.json")["embedding"][
        "files"
    ].items():
        assert filehash(MPNET / filename) == digest
    torch.set_num_threads(4)
    model = SentenceTransformer(str(MPNET), device="cpu", local_files_only=True)
    db = {}
    for family in off.alf.PREFIXES:
        entries = [d for d in docs if d["env_name"] == family]
        data = gzip.decompress(
            (BASE_OUT / "index" / (family + ".faiss.gz")).read_bytes()
        )
        idx = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8))
        assert idx.ntotal == len(entries)
        db[family] = (entries, idx)

    def search(g, task):
        text = task.replace("\n", " ")
        token_count = len(model.tokenizer(text)["input_ids"])
        assert token_count <= model.max_seq_length
        vector = model.encode([text], show_progress_bar=False)
        entries, idx = db[g["task_type"]]
        scores, hits = idx.search(vector, cat["candidate_buffer"])
        buffer = [
            (entries[i], float(score)) for i, score in zip(hits[0], scores[0]) if i >= 0
        ]
        picked = []
        seen = set()
        for doc, _ in buffer:
            if doc["key"] == task + "___" + g["task_id"] or doc["key"] in seen:
                continue
            picked.append(doc)
            seen.add(doc["key"])
            if len(picked) == 2:
                break
        return dict(
            query_task_id=g["task_id"],
            query_game_id=g["game_id"],
            query_text=task,
            retrieval_tokens=token_count,
            candidate_trajectory_ids=[d["shortest_id"] for d, _ in buffer],
            candidate_scores=[s for _, s in buffer],
            selected_trajectory_ids=[d["shortest_id"] for d in picked],
            selected_trajectory_contents=[
                d["task"] + "\n" + d["shortest"] for d in picked
            ],
        )

    known = lines(BASE_OUT / "retrieval_trace.jsonl")
    for g, r in zip(read(BASE_OUT / "test_manifest.json")["games"], known, strict=True):
        same = search(g, g["official_task"])
        for k in same:
            if k == "candidate_scores":
                assert np.allclose(same[k], r[k], rtol=1e-6, atol=1e-6)
            else:
                assert same[k] == r[k], (g["task_id"], k)
    games = read(OUT / "independent_manifest.json")["games"]
    jsonl(
        OUT / "independent_retrieval.jsonl",
        [search(g, g["official_task"]) for g in games],
    )
    save(
        OUT / "retrieval_check.json",
        dict(
            known_queries_reproduced=len(known),
            independent_queries=len(games),
            index_source="ExpeL-0 immutable serialized indexes",
            catalog_sha256=filehash(BASE_OUT / "retrieval_catalog.json"),
        ),
    )
