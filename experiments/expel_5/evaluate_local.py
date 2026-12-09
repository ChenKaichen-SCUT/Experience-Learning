"""Bind a frozen byte string to the existing third-step history argument without changing ExpeL-4."""
from contextlib import ExitStack
from unittest.mock import patch
from common5 import *

def plan_for(batch):
    out=batch_dir(batch);ls={x["t"]:x for x in jl(out/"local_experiences.jsonl")}
    freeze=get(out/"extraction_freeze.json")
    assert freeze["local"]==fh(out/"local_experiences.jsonl") and freeze["results"]==fh(out/"extraction_results.jsonl")
    jobs=[]
    for row in manifest(batch):
        t=row["t"];l=ls[t];p,st,c=pre(t);orig=catalog()[row["source"]];local=l["selected_content"]
        b=replaced(c["next_static_request"],catalog()[row["static_ids"][0]],orig)
        cr=replaced(c["next_static_request"],catalog()[row["static_ids"][0]],local)
        assert b==cr if orig==local else replaced(b,orig,local)==cr
        assert tag(b)==row["B_request"] and texthash(local)==l["selected_content_sha256"]
        jobs.append(dict(t=t,game_id=row["game_id"],source=row["source"],local_id="local/"+texthash(local),prefix_sha256=st["prefix_sha256"],
            B_request_sha256=tag(b),C_request_sha256=tag(cr),reuse_B=(b==cr),static_ids=row["static_ids"],A=row["A"],B=row["B"]))
    return dict(batch=batch,extraction_freeze=tag(freeze),jobs=jobs)
def plan(batch):lock(batch_dir(batch)/"execution_plan.json",plan_for(batch))
def execute(batch):
    out=batch_dir(batch);p=get(out/"execution_plan.json"); assert p==plan_for(batch)
    sig=tag(p);ls={x["t"]:x for x in jl(out/"local_experiences.jsonl")}; model=runtime()
    import branch4,world4
    games={g["task_id"]:g for g in get(E4/"independent_test_manifest.json")["games"]}
    reports=[];proofs=[]
    with ExitStack() as stack:
        worker=None
        for j in p["jobs"]:
            t=j["t"];a=j["A"];b=j["B"];l=ls[t];prefix,st,core=pre(t)
            original=ungz(E4/b["file"])
            if j["reuse_B"]:
                where=E4/b["file"];r=original["episode"];proof=original["proof"];mode="reused_B"
            else:
                where=out/"local_episodes"/(t+".json.gz")
                if not where.exists():
                    if worker is None:
                        stack.enter_context(model.serving());assert get(OUT/"model_runtime.json")==get(E4/"model_runtime.json")
                        worker=stack.enter_context(world4.worker("valid_train","expel5-"+batch))
                    contents=dict(catalog(),**{j["local_id"]:l["selected_content"]})
                    with patch.object(branch4,"content",lambda:contents):
                        proof,r=branch4.run(worker,games[t],games[t]["reset_sha256"],j["static_ids"],"local-"+batch,"C",sig,prefix=core,history=j["local_id"])
                    gz(where,dict(proof=proof,episode=r))
                data=ungz(where);r=data["episode"];proof=data["proof"];mode="new_local"
                assert r["freeze_id"]==sig
            baseproof=original["proof"]
            assert {k:v for k,v in proof.items() if k not in ("substitution","branch_request_sha256")}=={k:v for k,v in baseproof.items() if k not in ("substitution","branch_request_sha256")}
            assert r["trajectory"][:3]==core["trajectory"] and r["model_calls"][:r["prefix_calls"]]==core["model_calls"]
            first=(r["model_calls"][r["prefix_calls"]:] or r["refused_requests"])[0]["request"]
            assert tag(first)==j["C_request_sha256"]==proof["branch_request_sha256"] and r["game_id"]==j["game_id"] and proof["remaining"]==17
            proofs.append(dict(t=t,mode=mode,A_first_request=tag(core["next_static_request"]),B_first_request=j["B_request_sha256"],C_first_request=tag(first),proof=proof))
            reports.append(dict(t=t,mode=mode,file=ref(where) if mode=="reused_B" else where.relative_to(out).as_posix(),episode_sha256=tag(r),success=int(r["success"]),
                ending=r["termination_reason"],new_env_steps=(r["new_env_steps"] if mode=="new_local" else 0),new_cost=(r["new_cost"] if mode=="new_local" else costs([])),
                path_cost=r["path_cost"],path_env_steps=r["env_steps"],seconds=(r["seconds"] if mode=="new_local" else 0)))
            print("continuation",batch,len(reports),"/",len(p["jobs"]),t,mode,flush=True)
    locked_lines(out/"prefix_verification.jsonl",proofs);locked_lines(out/"local_evaluation_episodes.jsonl",reports)
    ev=WORK/("local-"+batch+"_events.jsonl");locked_lines(out/"environment_events.jsonl",jl(ev) if ev.exists() else [])
if __name__=="__main__": {"plan":plan,"execute":execute}[sys.argv[1]](sys.argv[2] if len(sys.argv)>2 else "pilot")
