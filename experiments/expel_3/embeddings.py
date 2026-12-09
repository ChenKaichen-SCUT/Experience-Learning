"""Compute only visible features, and make portable verification possible without weights."""
from itertools import combinations
from math import fsum
from struct import iter_unpack
import gzip
from io3 import OUT, ROOT, ZERO, fh, get, gz, put, raw, sha


def geometry(keys, vectors):
    mat={k:{} for k in keys}
    for i,j in combinations(range(len(keys)),2):
        d=round(fsum((x-y)**2 for x,y in zip(vectors[i],vectors[j],strict=True)),12)
        mat[keys[i]][keys[j]]=d
        mat[keys[j]][keys[i]]=d
    for k in keys:
        mat[k][k]=0.
    return mat


def decode(b,dim):
    return list(iter_unpack("<"+"f"*dim,b))


def encode():
    import torch
    import sentence_transformers
    from sentence_transformers import SentenceTransformer
    import time
    start=time.perf_counter()
    folder=ROOT/".local/models/all-mpnet-base-v2"
    model_info=get(ZERO/"environment_info.json")["embedding"]
    assert all(fh(folder/k)==v for k,v in model_info["files"].items())
    torch.set_num_threads(4)
    m=SentenceTransformer(str(folder),device="cpu",local_files_only=True)
    contexts={v["visible_sha256"]:v["description"].replace("\n"," ") for v in get(OUT/"visible_tasks.json").values()}
    keys=sorted(contexts)
    texts=[contexts[k] for k in keys]
    lengths=[len(v) for v in m.tokenizer(texts,truncation=False)["input_ids"]]
    assert max(lengths)<=m.max_seq_length
    X=m.encode(texts,batch_size=16,show_progress_bar=False,convert_to_numpy=True,normalize_embeddings=False)
    assert all(abs(float(sum(float(z)**2 for z in row))-1)<1e-5 for row in X)
    b=X.astype("<f4").tobytes()
    raw(OUT/"context_vectors.f32.gz",gzip.compress(b,mtime=0))
    gz(OUT/"context_distances.json.gz",geometry(keys,decode(b,X.shape[1])))
    put(OUT/"embedding_manifest.json",dict(model="sentence-transformers/all-mpnet-base-v2",revision=model_info["revision"],
        files=model_info["files"],unique_context_keys=keys,dimensions=X.shape[1],dtype="little-endian row-major float32",
        vectors_sha256=sha(b),distance_sha256=fh(OUT/"context_distances.json.gz"),max_input_tokens=max(lengths),
        max_seq_length=m.max_seq_length,device="cpu",batch_size=16,torch=torch.__version__,sentence_transformers=sentence_transformers.__version__,
        wall_seconds=time.perf_counter()-start))


if __name__=="__main__":
    encode()
