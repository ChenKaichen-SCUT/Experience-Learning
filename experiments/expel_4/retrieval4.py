"""Use the existing per-family FAISS indexes for the independent data adapter and native full baseline."""
import gzip
from shared4 import OUT,THREE,ZERO,content,fh,fix,get,jl,sha,tag
from state_context_encoder import backend,vectors


def retrieve():
    import faiss,numpy as np
    m=backend(); games=get(OUT/"independent_test_manifest.json")["games"]
    cat=get(ZERO/"retrieval_catalog.json")
    meta=get(THREE.parent.parent/"expel_2"/"outputs"/"intervention_manifest.json")["example_metadata"]
    docs=cat["docs"]; contents=content()
    aliases=get(THREE/"feedback_dataset_summary.json")["content_aliases"]
    indexes={}
    for family in sorted({g["task_type"] for g in games}):
        ents=[d for d in docs if d["env_name"]==family]
        p=ZERO/"index"/(family+".faiss.gz")
        idx=faiss.deserialize_index(np.frombuffer(gzip.decompress(p.read_bytes()),dtype=np.uint8))
        assert idx.ntotal==len(ents)
        indexes[family]=ents,idx
    def one(g):
        text=g["official_task"].replace("\n"," "); n=len(m.tokenizer(text,truncation=False)["input_ids"])
        if n<=m.max_seq_length:
            vec=m.encode([text],show_progress_bar=False)
        else:
            vs,_=vectors(m,{"x":text});vec=np.array([vs["x"]])
        docs,idx=indexes[g["task_type"]]
        ds,ids=idx.search(vec,cat["candidate_buffer"])
        ranking=[(docs[j],float(d)) for j,d in zip(ids[0],ds[0],strict=True) if j>=0]
        shortest=[x["shortest_id"] for x,d in ranking]
        ranks={h:(d,i+1) for i,(h,(_,d)) in enumerate(zip(shortest,ranking,strict=True))}
        picked=[]
        for d,_ in ranking:
            if d["key"]!=g["official_task"]+"___"+g["task_id"] and d["key"] not in [x["key"] for x in picked]:
                picked.append(d)
            if len(picked)==2:break
        out=[]
        for h,variants in sorted(aliases.items()):
            if meta[h]["task_family"]!=g["task_type"]:continue
            dist,rank,ns=min((*ranks[meta[z]["shortest_id"]],int(meta[z]["shortest_id"]!=z)) for z in variants)
            out.append(dict(content=h,distance=dist,document_rank=rank,non_shortest=ns))
        static=[f"static/{g['task_type']}/{j}" for j in range(2)]
        return dict(t=g["task_id"],game_id=g["game_id"],description=g["official_task"],visible_sha256=g["visible_sha256"],
            static=static,static_hashes=[tag(contents[h]) for h in static],candidates=out,
            candidate_documents=shortest,original_scores=[d for _,d in ranking],
            full_ids=[d["shortest_id"] for d in picked],retrieval_tokens=n,source_indexes={g["task_type"]:fh(ZERO/"index"/(g["task_type"]+".faiss.gz"))})
    # Independently check the exact candidate ordering against all 134 prior native queries.
    old=get(ZERO/"test_manifest.json")["games"]
    for g,r in zip(old,jl(ZERO/"retrieval_trace.jsonl"),strict=True):
        q=one(dict(g,visible_sha256=sha(g["official_task"].encode())))
        assert q["full_ids"]==r["selected_trajectory_ids"] and q["candidate_documents"]==r["candidate_trajectory_ids"]
        assert np.allclose(q["original_scores"],r["candidate_scores"],atol=1e-6,rtol=1e-6)
    fix(OUT/"test_visible_catalog.json",{g["task_id"]:one(g) for g in games})

if __name__=="__main__":retrieve()
