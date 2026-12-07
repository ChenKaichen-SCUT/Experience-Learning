"""Frozen task-similarity retrieval and counterfactual audit of the official length filter."""

import gzip
import os
import time

from expel_paths import EMBED_REV, MPNET, OUT, WORK, filehash, game_task, jsonl, lines, read, save, write
import upstream as official


def build():
    import faiss
    import numpy as np
    import tiktoken
    import torch
    from sentence_transformers import SentenceTransformer

    os.environ["TIKTOKEN_CACHE_DIR"] = str(WORK / "tokenizer-cache")
    enc = tiktoken.encoding_for_model("gpt-3.5-turbo")
    limit = max(len(enc.encode(ex)) for values in official.alf.FEWSHOTS.values() for ex in values)
    assert filehash(MPNET/"model.safetensors") == "78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658"
    torch.set_num_threads(4)
    embed = SentenceTransformer(str(MPNET), device="cpu", local_files_only=True)
    docs = {}
    pool = lines(OUT/"experience_pool.jsonl")
    for r in pool:
        if r["success"]:
            key = r["task_description"]+"___"+r["game_alias"]
            docs.setdefault(key, []).append({"id":r["trajectory_id"], "trajectory":r["trajectory_text"]})
    offset = 100000
    for family, examples in official.alf.FEWSHOTS.items():
        for i, example in enumerate(examples):
            parts = example.split("\n")
            key = "\n".join(parts[:3])+"___"+str(offset)
            docs[key] = [dict(id=f"static/{family}/{i}", trajectory="\n".join(parts[3:]))]
            offset += 1
    catalog = []
    for key, entries in docs.items():
        shortest = min(entries, key=lambda r:len(r["trajectory"]))
        catalog.append(dict(key=key, task=key.split("___")[0], env_name=official.utils.get_env_name_from_task(key,"alfworld"),
                            trajectories=entries, shortest_id=shortest["id"], shortest=shortest["trajectory"],
                            official_fewshot_tokens=len(enc.encode(shortest["trajectory"]))))
    vectors = embed.encode([r["task"].replace("\n"," ") for r in catalog], show_progress_bar=False)
    assert np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5)
    indexes = {}
    for family in official.alf.PREFIXES:
        ids = [i for i,r in enumerate(catalog) if r["env_name"]==family]
        index = faiss.IndexFlatL2(vectors.shape[1])
        index.add(vectors[ids])
        indexes[family] = (ids,index)
        write(OUT/"index"/(family+".faiss.gz"), gzip.compress(faiss.serialize_index(index).tobytes(),mtime=0))
    save(OUT/"retrieval_catalog.json",dict(model="sentence-transformers/all-mpnet-base-v2",revision=EMBED_REV,
         normalize_module=True, distance="FAISS IndexFlatL2, squared Euclidean, ascending",
         max_fewshot_tokens_auto=limit, candidate_buffer=8, docs=catalog))
    games, resets = read(OUT/"test_manifest.json")["games"], read(OUT/"test_resets.json")
    assert {r["game_id"] for r in pool}.isdisjoint(g["game_id"] for g in games)
    traces = []
    for g in games:
        start = time.perf_counter()
        task = game_task(resets[g["task_id"]])
        text = task.replace("\n"," ")
        token_ids = embed.tokenizer(text)["input_ids"]
        assert len(token_ids)<=embed.max_seq_length
        query = embed.encode([text],show_progress_bar=False)
        ids,index = indexes[g["task_type"]]
        distances, hits = index.search(query,8)
        buffer = [(catalog[ids[i]],float(d)) for i,d in zip(hits[0],distances[0]) if i>=0]
        selected, old_selected, excluded, seen = [], [], [], set()
        for doc,dist in buffer:
            key = doc["key"]
            if key == task+"___"+g["task_id"] or key in seen:
                excluded.append(dict(id=doc["shortest_id"], reason="same task key"))
                continue
            seen.add(key)
            if len(old_selected)<2 and doc["official_fewshot_tokens"]<=limit:
                old_selected.append(doc["shortest_id"])
            if len(selected)<2:
                selected.append(doc)
            else:
                excluded.append(dict(id=doc["shortest_id"],reason="two examples already selected"))
        for doc in catalog:
            if doc["env_name"]!=g["task_type"]:
                excluded.append(dict(id=doc["shortest_id"],reason="official task-family filter"))
            elif doc["key"] not in seen:
                excluded.append(dict(id=doc["shortest_id"],reason="outside buffer"))
            excluded.extend(dict(id=h["id"],reason="longer same-task success (stable first tie)") for h in doc["trajectories"] if h["id"]!=doc["shortest_id"])
        chosen = [r["shortest_id"] for r in selected]
        traces.append(dict(query_task_id=g["task_id"], query_text=task, query_game_id=g["game_id"],
            candidate_trajectory_ids=[r["shortest_id"] for r,d in buffer],candidate_scores=[d for r,d in buffer],
            selected_trajectory_ids=chosen,selected_trajectory_contents=[r["task"]+"\n"+r["shortest"] for r in selected],
            excluded_candidates=excluded,original_length_filter_selected=old_selected,
            length_filter_changed=(old_selected!=chosen),retrieval_time=time.perf_counter()-start,
            retrieval_tokens=len(token_ids),generative_tokens=0))
    jsonl(OUT/"retrieval_trace.jsonl",traces)
