"""Trusted projection. At prediction time each job is given only its isolated training shard."""
from collections import defaultdict
from io3 import OUT, WORK, dumpjl, fh, get, jl, put, tag


def splits(visible):
    by={k:sorted(t for t,q in visible.items() if q["cohort"]==k) for k in ("U","V")}
    jobs={}
    def add(name,possible,test):
        test=sorted(test)
        gids={visible[t]["game_id"] for t in test}
        keys={visible[t]["visible_sha256"] for t in test}
        excluded={t:[k for k,hit in (("game_id",visible[t]["game_id"] in gids),("visible_text",visible[t]["visible_sha256"] in keys)) if hit]
                  for t in sorted(possible) if visible[t]["game_id"] in gids or visible[t]["visible_sha256"] in keys}
        train=sorted(set(possible)-set(excluded))
        assert not set(test)&set(train)
        jobs[name]=dict(train_games=train,test_games=test,excluded_train=excluded,
                        distinct_train_texts=len({visible[t]["visible_sha256"] for t in train}),distinct_test_texts=len(keys))
    add("A",by["U"],by["V"])
    add("B",by["V"],by["U"])
    for k,ts in by.items():
        groups=defaultdict(list)
        for t in ts:
            groups[visible[t]["visible_sha256"]].append(t)
        folds=[[] for _ in range(5)]
        for key in sorted(groups,key=lambda x:(-len(groups[x]),tag([42,x]))):
            folds[min(range(5),key=lambda i:(len(folds[i]),i))].extend(groups[key])
        for i,fold in enumerate(folds):
            add(k+str(i+1),set(ts)-set(fold),fold)
    return jobs


def project(rows):
    return [dict(id=f["feedback_id"],t=f["target"],h=f["content_id"],s=f["slot"],c=f["companion_sha256"],d=f["delta"]) for f in rows]


def split():
    visible=get(OUT/"visible_tasks.json")
    jobs=splits(visible)
    reduced=project(jl(OUT/"experience_feedback.jsonl"))
    assert len({r["id"] for r in reduced})==len(reduced)
    for name,j in jobs.items():
        p=WORK/"shards"/(name+".jsonl")
        train=set(j["train_games"])
        dumpjl(p,[r for r in reduced if r["t"] in train])
        j["training_shard_sha256"]=fh(p)
    put(OUT/"split_manifest.json",dict(jobs=jobs,
        visible_groups={t:dict(game_id=q["game_id"],text=q["visible_sha256"],cohort=q["cohort"]) for t,q in visible.items()}))


if __name__=="__main__":
    split()
