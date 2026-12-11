"""Reconstruct the bank, retrieval, candidates, actual dispatches, terminal outcomes and costs offline."""
from collections import defaultdict
from common12 import *
def main(release=True):
    from checkpoint import check
    from build_action_memory import build as build_memory
    from select_diagnostic_states import build as select
    from retrieve_action_evidence import index_rows,Retriever,source_state,keys
    from generate_experience_candidate import messages,parsed
    from controlled_candidate_branch import gmap,identity,original_choice
    from risk12 import Diagnostic
    from verify_native12 import replay
    from evaluate_candidates import compute
    from costs12 import compute as costs
    from source_audit import main as check_raw_sources
    import numpy as np
    from threadpoolctl import threadpool_limits
    assert check()==get(OUT/"checkpoint_manifest.json")
    am=get(OUT/"action_memory_manifest.json");bank,meta,refs=build_memory()
    assert bank==lines(OUT/"action_experience_bank.jsonl.gz") and all(am[k]==v or (k=="action_count_histogram" and {str(a):b for a,b in v.items()}==am[k]) for k,v in meta.items());verify_files(am["files"])
    assert refs=={r["episode_hash"]:r["locators"] for r in stream(OUT/"source_receipt_locators.jsonl.gz")}
    manifest,ps=select();assert manifest==get(OUT/"diagnostic_state_manifest.json") and ps==lines(OUT/"generation_inputs.jsonl.gz")
    alg=get(OUT/"algorithm_freeze.json");cf=get(OUT/"candidate_freeze.json");of=get(OUT/"outcome_freeze.json")
    assert cf["algorithm"]==fh(OUT/"algorithm_freeze.json") and of["candidate_freeze"]==fh(OUT/"candidate_freeze.json")
    for d in (alg,cf,of):verify_files(d["files"])
    index=index_rows();ri=get(OUT/"retrieval_index_manifest.json");assert index==lines(OUT/"retrieval_index.jsonl.gz") and len(index)==ri["states"] and ri["index_sha256"]==fh(OUT/"retrieval_index.jsonl.gz") and ri["memory_sha256"]==fh(OUT/"action_experience_bank.jsonl.gz")
    risk=Diagnostic();retr=Retriever(risk.bank);parse,canon=commands();gs=gmap()
    pred={r["t"]:r for r in lines(OUT/"candidate_risk_predictions.jsonl")}
    cand={r["t"]:r for r in stream(OUT/"candidate_generation_results.jsonl.gz")}
    ev={r["t"]:r for r in stream(OUT/"retrieved_evidence.jsonl.gz")}
    pk={r["t"]:r["packet"] for r in ps};ops={r["t"]:r for r in lines(OUT/"original_replay_proofs.jsonl")}
    eps={(r["t"],r["arm"]):r for r in lines(OUT/"controlled_execution_episodes.jsonl")}
    proofs={(r["t"],r["arm"]):r for r in lines(OUT/"prefix_verification.jsonl")}
    assert len(states())==len(cand)==len(pred)==len(ev)==len(ops)==len(pk)==15 and len(eps)==len(proofs)==30
    worst=0.;nreq=0;physical=0;learn=set(am["learning_games"]);oldconf=get(E[11]/"native_replay_reference.json")["static"]
    for d in oldconf.values():assert fh(ROOT/d["source"])==d["source_file_sha256"]
    with threadpool_limits(4):
        for st in states():
            t=st["t"];g=gs[t];pkt=pk[t];b=pkt["state"];n=st["decision_step"];r=cand[t];src=ev[t]["sources"];pr=pred[t];orig=pkt["original_proposal"]
            assert r["packet_sha256"]==tag(pkt)==st["packet_sha256"] and ev[t]["query_sha256"]==tag(b)==pr["visible_sha256"]
            assert r["original_proposal"]==orig and r["original_dispatch"]==canon(orig)[1]
            found=retr.recall(b);assert found==src and len(src)==len({v["source_game_id"] for v in src})==3
            # Independent scalar cosine over every eligible source. Select each game's best
            # state first, then compare the three independent game winners with the recorded set.
            query=keys(b);per_game={}
            for other in index:
                vals=[]
                for field,h in other["field_keys"].items():
                    j=query[field]
                    if h is None or j is None:vals.append(0.);continue
                    a=np.asarray(risk.bank[h],dtype="float64");z=np.asarray(risk.bank[j],dtype="float64")
                    vals.append(float(np.dot(a,z)/(np.linalg.norm(a)*np.linalg.norm(z))))
                key=(-sum(vals)/4,other["state_id"]);game=other["source_game_id"]
                per_game[game]=min(key,per_game.get(game,key))
            independent=sorted(per_game.values())[:3]
            assert all(sid==s["state_id"] and abs(-v-s["similarity"])<1e-12 for (v,sid),s in zip(independent,src,strict=True))
            assert all(v["source_game_id"] in learn and v["source_game_id"]!=g["game_id"] and th(v["evidence"]["source_state"]["initial_observation"])!=st["opening_sha256"] for v in src)
            assert pr["model_sha256"]==PARAM_SHA and pr["feature_version"]==risk.version
            original=original_choice(orig);old=archive(t);o=ops[t];assert o["source"]==rel(oldpath(t)) and fh(ROOT/o["source"])==o["source_sha256"] and not old["success"]
            cid=identity(st,orig,original);assert cid==o["condition_id"];known={cid:("O",o["source"],o["proof"])}
            nbase,_=replay(old,g,st,original,o["proof"]);nreq+=nbase
            assert nbase==o["all_original_requests"] and len(old["trajectory"])==o["original_actions"]
            for arm in ("O",*ARMS):
                c=original
                if arm!="O":
                    c=r["arms"][arm];rq=dict(oldconf[g["task_type"]]["request_config"],messages=messages(pkt,[v["evidence"] for v in src] if arm=="G1" else []),cache_prompt=False)
                    assert c["request"]==rq and c["receipt"]["request_sha256"]==c["request_sha256"]==tag(rq)
                    assert all(c[k]==v for k,v in parsed(c["receipt"],orig,n,parse,canon).items())
                    z=eps[t,arm];pp=proofs[t,arm];cid=identity(st,orig,c);isnew=cid not in known
                    assert z["condition_id"]==cid and z["physical_new_condition"]==isnew and fh(ROOT/z["source"])==z["source_sha256"]
                    if isnew:
                        assert z["source"]==rel(OUT/"branches"/(t+"-"+arm+".json.gz"));ep=unz(ROOT/z["source"])
                        assert ep["condition_id"]==cid and ep["source_arm"]==arm and ep["parent"]==st["parent"] and ep["candidate_freeze_sha256"]==fh(OUT/"candidate_freeze.json")
                        proof=ep["prefix_verification"];m,k=replay(ep,g,st,c,proof);assert k==ep["replayed_base_calls"] and ep["base_calls"][:k]==old["base_calls"][:k];nreq+=m;physical+=1
                        known[cid]=(arm,z["source"],proof)
                    owner,path,proof=known[cid];assert (owner,path)==(z["owner"],z["source"])
                    assert pp==dict(**proof,arm=arm,owner=owner,source=path)
                    ep=old if owner=="O" else unz(ROOT/path);step=ep["trajectory"][n-1]
                    assert tag(step["environment"])==z["actual_receipt_sha256"] and step["dispatched"]==z["final_dispatch"]==c["final_dispatch"] and ep["success"]==z["success"] and feedback(step)==z["actual_no_effect"]
                sc=pr["scores"][arm];act=c["final_dispatch"];ref=risk.ref(b,act)
                assert sc["dispatch"]==act and tag([b,act])==sc["input_sha256"] and sc["features"]==ref
                err=abs(float(risk.batch([ref])[0])-sc["risk"]);worst=max(worst,err)
                if arm=="O":assert abs(sc["risk"]-st["old_original_risk"])<1e-7
    assert worst<=1e-7 and physical==of["new_paths"]
    ts,cs,metrics,case=compute();assert metrics==get(OUT/"metrics_summary.json") and case==lines(OUT/"case_evidence.jsonl.gz")
    for name,rows in [("task_comparison",ts),("candidate_comparison",cs)]:
        assert [{k:("" if v is None else str(v)) for k,v in q.items()} for q in rows]==csvrows(OUT/(name+".csv"))
    assert costs()==get(OUT/"cost_summary.json")
    evidence_count,witness_count=check_raw_sources(False)
    if release:
        seal=get(OUT/"release_manifest.json");verify_files(seal["files"])
        assert set(seal["files"])=={rel(p) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}
        assert all(s.startswith("experiments/expel_12/") for s in git("diff","--name-only",BASE,"HEAD").splitlines())
        prev=BASE
        for d in seal["stages"]:
            h=d["commit"];git("merge-base","--is-ancestor",prev,h);git("merge-base","--is-ancestor",h,"HEAD");prev=h
            for f in d["files"]:assert git("rev-parse",h+":"+f)==git("hash-object",str(ROOT/f))
    print(json.dumps(dict(historical_conditions=len(bank),retrieval_states=len(index),diagnostic_parents=len(states()),recomputed_retrievals=15,historical_choices_traced_to_original_receipts=evidence_count,historical_choice_outcome_witnesses=witness_count,candidate_requests=30,recomputed_risks=45,maximum_risk_error=worst,logical_branches=len(eps),new_real_paths=physical,verified_base_request_receipts=nreq,paired=metrics["all"]["terminal"]),sort_keys=True),flush=True)
if __name__=="__main__":main("--pre-release" not in sys.argv)
