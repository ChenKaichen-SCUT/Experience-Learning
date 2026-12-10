"""Offline independent receipt, prompt, model, training isolation, gate and cost checks."""
import argparse,contextlib,io,hashlib,tempfile
import numpy as np
from common10 import *
from engineering.temporal import input_only,feedback_label
def verify_inputs():
    cp=get(OUT/"checkpoint_manifest.json")
    for n,h in cp["sha256"].items():assert fh(ROOT/n)==h,n
    for n,h in cp["git_trees_including_reports_data_code_models"].items():assert git("rev-parse","HEAD:experiments/"+n)==h
    for n,h in cp["tags"].items():assert git("rev-parse",n+"^{}")==h
    assert all(name.startswith("experiments/expel_10/") for name in git("diff","--name-only",BASE,"HEAD").splitlines())
    raw_seal=get(OUT/"controlled_raw_seal.json")
    assert len(raw_seal["files"])==64 and all(fh(ROOT/n)==h for n,h in raw_seal["files"].items())
    for name in ("controlled_execution_freeze.json","formal_evaluation_freeze.json"):
        for n,h in get(OUT/name)["files"].items():assert fh(ROOT/n)==h,(name,n)
    assert git("merge-base","--is-ancestor",BASE,"HEAD")==""
    from select_controlled_states import project,archived
    from train_arbiter import materialize
    from joint_policy import decide
    from online_predictor import read_npz
    pool=get(OUT/"prospective_pool.json");new=get(OUT/"new_game_manifest.json")
    assert pool["identity_screen"]==fh(HERE/"prepare_new_games.py")
    worlds={g["game_id"]:g for g in get(E[4]/"independent_test_manifest.json")["games"]}
    old=get(E[0]/"test_manifest.json");seen=get(E[1]/"independent_manifest.json");used=get(E[4]/"independent_test_manifest.json")
    prior=old["prior_identities"]+old["games"]+old["excluded"]+seen["games"]+seen["exclusions"]+used["games"]+used["exclusions"]
    keys=("path","game_id","game_sha256","initial_sha256","metadata_sha256","initial_goal_fingerprint")
    banned={k:{r[k] for r in prior if k in r} for k in keys}
    oldtext={r["official_task"] for r in prior if r.get("official_task")}|{r["visible_text"] for r in get(E[1]/"cohort_audit_inputs.json")["earlier_visible_tasks"]}
    rooms={v.rpartition("\n\n")[0] for v in oldtext};resets=unz(OUT/"new_resets.json.gz")
    receipts={r["game_id"]:r for r in stream(OUT/"discovery_resets.jsonl.gz")}
    assert len(receipts)==len(new["discovery_events"])
    for ev in new["discovery_events"]:
        r=receipts[ev["game_id"]];assert ev["sha256"]==r["sha256"]==tag(r["reset"]) and r["game_id"]==r["reset"]["game_id"]
    for rs in new["screened"]:
        if rs["status"]=="excluded_after_reset":
            v=receipts[rs["game_id"]];assert v["sha256"]==rs["reset_sha256"]
            txt=v["reset"]["observation"].removeprefix("-= Welcome to TextWorld, ALFRED! =-\n\n").strip()
            if "identical_visible_opening" in rs["reasons"]:assert txt.rpartition("\n\n")[0] in rooms
    selected_ids=[r["game_id"] for r in new["screened"] if r["status"]=="selected"]
    assert selected_ids==[g["game_id"] for g in new["games"]]
    order=[r["split"] for r in new["screened"]];assert order==sorted(order,key=("valid_train","train").index)
    for split,registered in pool["ordered"].items():
        screened=[r for r in new["screened"] if r["split"]==split]
        assert [r["game_id"] for r in screened]==sorted((r["game_id"] for r in screened),key=lambda g:tag([42,g]))
        possible=[r["game_id"] for r in screened if r["game_id"] in set(registered)]
        assert possible==registered[:len(possible)]
    new_sem=set()
    assert all(pool["ordered"][split]==sorted(pool["ordered"][split],key=lambda g:tag([42,g])) for split in pool["ordered"])
    for g in new["games"]:
        assert all(g[k] not in banned[k] for k in keys)
        for k in keys:banned[k].add(g[k])
        assert g["game_id"]==th(g["path"]) and g["game_id"] in pool["ordered"][g["split"]]
        r=resets[g["task_id"]];assert tag(r)==g["reset_sha256"] and r["game_id"]==g["game_id"] and not r["won"] and not r["done"]
        room=g["official_task"].rpartition("\n\n")[0];assert room not in rooms and th(room)==g["opening_sha256"] and g["official_task"] not in oldtext
        assert r["observation"].removeprefix("-= Welcome to TextWorld, ALFRED! =-\n\n").strip()==g["official_task"]
        sg=(room,g["path"].split("/")[0].rsplit("-",1)[0].lower());assert sg not in new_sem;new_sem.add(sg)
    mf=get(OUT/"controlled_state_manifest.json");sel=unz(OUT/"controlled_prefix_packets.json.gz")
    pairs=project();rows=mf["selection_and_reserves"];assert len(rows)==len(pairs)==379
    ids=set();quota={False:0,True:0}
    for r,q in zip(rows,pairs,strict=True):
        assert all(q[k]==r[k] for k in q if k!="status")
        if q["strict"] and quota[q["static_win"]]<8 and q["game_id"] not in ids:
            if r["status"]=="preflight_technical_mismatch":assert r["reason"];continue
            assert r["status"]=="selected";quota[q["static_win"]]+=1;ids.add(q["game_id"])
        else:assert r["status"]!="selected"
    assert quota=={False:8,True:8} and mf["selected"]==[s["pair_id"] for s in sel]
    for s in sel:
        ep=archived(s["prefix_source"]["locator"]);assert tag(ep)==s["prefix_source"]["episode_sha256"]
        for i,r in enumerate(s["prefix"]):assert all(v==ep["trajectory"][i][k] for k,v in r.items())
        for a in "EP":
            arm=s["arms"][a];ep=archived(arm["source"]["locator"]);assert tag(ep)==arm["source"]["episode_sha256"]
            r=ep["trajectory"][s["depth"]];assert (r["dispatched"],r["official_action"])==(arm["command"],arm["official_action"])
    tr,ex=materialize();assert tr==lines(OUT/"arbitration_dataset.jsonl.gz");m=get(OUT/"arbitration_model_manifest.json");assert m["excluded"]==ex
    pars=read_npz(OUT/"arbitration_parameters.npz");X=np.array([r["features"] for r in tr]);w=np.array([r["weight"] for r in tr]);y=np.array([r["target"] for r in tr])
    assert np.allclose(np.average(X,axis=0,weights=w),pars["mu"]);assert np.allclose(np.sqrt(np.average((X-pars["mu"])**2,axis=0,weights=w)),pars["sd"])
    Z=(X-pars["mu"])/pars["sd"];p=1/(1+np.exp(-(Z@pars["coef"]+pars["bias"])));delta=w*(p-y)
    assert np.max(np.abs(np.r_[Z.T@delta+pars["coef"],delta.sum()]))<1e-5
    pr=lines(OUT/"controlled_predictions.jsonl")
    assert all(decide([r["scores"][a] for a in "EP"],pars)==r["decision"] for r in pr)
    assert {r["game_id"] for r in tr}.isdisjoint(ids|{g["game_id"] for g in new["games"]})
    return sel
def verify_paths(sel):
    sys.path.append(str(E[6].parent))
    from native_adapter import portable_parser,canon_function
    from continuation_policy import visible
    wit=get(E[6]/"native_adapter_witness.json");parse=portable_parser(wit);canon=canon_function(wit)
    stpred={r["state_id"]:r["D_hat"] for r in stream(E[9]/"forecasts/UV_N/state.jsonl.gz")}
    raw0={s["t"]:s for s in sel};seen=set();n_calls=0
    static_refs={(r["t"],r["arm"]):r["receipt_file"] for r in csvrows(E[4]/"task_comparison.csv") if r["arm"] in ("B0","B1")}
    frozen=tag(get(OUT/"controlled_execution_freeze.json"))
    for f in sorted((OUT/"controlled_raw").glob("*/*.gz")):
        ep=unz(f);s=raw0[ep["t"]];pol=ep["policy"];arm=ep["arm"];assert ep["freeze"]==frozen and (s["t"],pol,arm) not in seen;seen.add((s["t"],pol,arm))
        src=unz(E[4]/static_refs[s["t"],"B1" if pol=="pi1" else "B0"]);ref=src.get("episode",src)
        rq=ref["model_calls"][0]["request"];assert len(rq["messages"])==1
        txt=rq["messages"][0]["content"];pref=tag([s["game_id"],tag(ep["initial"])]);steps=ep["trajectory"];n=s["depth"];assert ep["initial"]==ref["initial"]
        for i in range(n):
            r=steps[i];v=s["prefix"][i];assert all(r[k]==v[k] for k in v) and not r["model_call_indices"]
            txt+="\n> "+r["dispatched"]+"\n"+r["actor_feedback"];pref=tag([pref,r["dispatched"],r["actor_feedback"],tag(r["environment"])])
        assert pref==s["verified_prefix_hash"] and visible(ep["initial"],steps[:n])==s["before"]
        assert ep["before_forcing_request"]==dict(rq,messages=[dict(role="user",content=txt)])
        fork=steps[n];ch=s["arms"][arm];assert fork["dispatched"]==ch["command"] and fork["official_action"]==ch["official_action"] and not fork["model_call_indices"]
        post=ep["after_forced"];b=visible(ep["initial"],steps[:n+1]);assert b==post["visible_state"] and tag(b)==post["post_sha256"] and post["continuation_calls_so_far"]==0
        g=s["game_id"];rh=tag(ep["initial"]);sig=tag([g,rh,tag([g,rh,b]),tag([pref,fork["dispatched"],fork["actor_feedback"],tag(fork["environment"])])])
        assert abs(post["D_hat"]-stpred[sig])<1e-6 and post["receipt"]==tag(fork["environment"])
        txt+="\n> "+fork["dispatched"]+"\n"+fork["actor_feedback"];at=0
        for r in steps[n+1:]:
            answer=None
            assert r["model_call_indices"]==list(range(at+1,at+1+len(r["model_call_indices"]))) and r["model_call_indices"]
            for ix in r["model_call_indices"]:
                c=ep["model_calls"][ix-1];assert c["step"]==r["step"] and c["request"]==dict(rq,cache_prompt=bool(at),messages=[dict(role="user",content=txt)])
                text=c["response"]["choices"][0]["message"]["content"].strip("\n").strip().replace("\n","");m,typ,other=parse(text,r["step"],False)
                assert (typ,m.content)==(c["parsed_type"],c["parsed_message"]);txt+="\n"+m.content;at+=1
                if typ=="action":answer=other["action"]
            assert canon(answer if answer is not None else "N/A")== (r["official_action"],r["dispatched"]);txt+="\n"+r["actor_feedback"]
        n_calls+=len(ep["model_calls"]);assert len(steps)<=20 and ep["terminal_success"]==steps[-1]["environment"]["won"]
        assert at==len(ep["model_calls"]) or ep["native_capacity_receipt"]
        actions=[e for e in ep["physical"] if e["kind"]=="action"];assert [(e["step"],e["command"],e["sha256"]) for e in actions]==[(r["step"],r["dispatched"],tag(r["environment"])) for r in steps]
    assert len(seen)==64
    return n_calls
def audit_outputs():
    import evaluate_controlled as c,analyze_formal as a,summarize as metrics
    from release import stage
    stage()
    from costs import tally
    def p(path,obj):assert get(path)==obj,path
    def j(path,rs):assert lines(path)==list(rs),path
    def csvcheck(path,rs):
        b=io.StringIO(newline="");import csv
        w=csv.DictWriter(b,fieldnames=list(rs[0]),lineterminator="\n");w.writeheader();w.writerows(rs);assert path.read_bytes()==b.getvalue().encode()
    def rawcheck(path,v):assert path.read_bytes()==v,path
    c.put=p;c.jl=j;c.csvout=csvcheck;a.put=p;a.jl=j;a.csvout=csvcheck;a.gzrows=j;a.raw=rawcheck
    m=c.evaluate();formal=a.analyze();cost,e=tally();metrics.put=p;metrics.main()
    assert cost==get(OUT/"cost_summary.json") and e==lines(OUT/"evidence_hashes.jsonl.gz")
    assert m==get(OUT/"metrics_summary.json")["controlled"] and formal==get(OUT/"metrics_summary.json")["formal"]
    release=get(OUT/"release_manifest.json");assert all(fh(ROOT/k)==v for k,v in release["files"].items())
    assert set(release["files"])=={rel(p) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--full",action="store_true");args=p.parse_args()
    sel=verify_inputs();n=verify_paths(sel);audit_outputs()
    if args.full:
        import regression as reg
        reg.put=lambda p,obj:None
        def check(p,r):
            old=get(p)
            for k in old:
                if k not in ("max_absolute_error","max_swap_error"):assert r[k]==old[k],k
        reg.locked=check;reg.main()
    print(f"Verified 16 games, 64 real controlled paths, {n} model responses, all paired results, training isolation and physical costs.",flush=True)
if __name__=="__main__":main()

