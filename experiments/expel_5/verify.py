"""Rebuild the decision-only export, extraction diagnosis, native histories, comparisons and costs."""
import hashlib
import importlib.util
import math
import subprocess
import tempfile
from unittest.mock import patch
from common5 import *
def sibling(name):
    s=importlib.util.spec_from_file_location("localfive_"+name,HERE/(name+".py"))
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def inventory():
    return dict(start=START,source={p.name:fh(p) for p in HERE.iterdir() if p.is_file()},
        outputs={p.relative_to(OUT).as_posix():fh(p) for p in OUT.rglob("*") if p.is_file() and p!=OUT/"release_manifest.json"})
def same(a,b):
    if isinstance(a,dict):return {str(k) for k in a}==set(b) and all(same(v,b[str(k)]) for k,v in a.items())
    if isinstance(a,(list,tuple)):return len(a)==len(b) and all(same(u,v) for u,v in zip(a,b))
    if isinstance(a,float):return math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-10)
    return a==b
def verify_batch(batch,full):
    from prepare_pilot import prepare_row
    from extract_local_experience import make_local
    import verify_evidence as prior
    # A/B receipts and next-step forecasts are rebuilt with the frozen adapter. Analysis never feeds back.
    from evaluate_local import plan_for
    out=batch_dir(batch);ro=manifest(batch);q=jl(out/"extraction_requests.jsonl");x=jl(out/"extraction_results.jsonl");l=jl(out/"local_experiences.jsonl")
    F=get(out/"extraction_freeze.json")
    for key,f in (("requests","extraction_requests.jsonl"),("results","extraction_results.jsonl"),("local","local_experiences.jsonl")):assert F[key]==fh(out/f)
    assert F["prompt"]==fh(HERE/"extractor_prompt.txt") and F["algorithm"]==fh(HERE/"extract_local_experience.py") and F["design"]==fh(HERE/"design.json") and F["runtime"]==fh(OUT/"model_runtime.json")
    assert q==[prepare_row(r) for r in ro]
    plan=get(out/"execution_plan.json");assert plan==plan_for(batch)
    es=jl(out/"local_evaluation_episodes.jsonl");ps=jl(out/"prefix_verification.jsonl");lengths=get(OUT/"tokenizer_lengths.json")
    events=jl(out/"environment_events.jsonl");e_by={}
    for e in events:e_by.setdefault(e["target"],[]).append(e)
    for r,qq,xx,ll,j,e,p in zip(ro,q,x,l,plan["jobs"],es,ps,strict=True):
        t=r["t"];ctx=qq["current"];assert t==qq["t"]==xx["t"]==ll["t"]==j["t"]==e["t"]==p["t"]
        assert qq["request_sha256"]==xx["request_sha256"]==xx["receipt"]["request_sha256"]==tag(qq["request"])
        assert qq["request"]["max_tokens"]==-1 and "stop" not in qq["request"] and not qq["request"]["cache_prompt"] and not qq["request"]["chat_template_kwargs"]["enable_thinking"]
        assert set(ctx)=={"current_task","initial_observation","execution_history","latest_observation","remaining_steps","proposed_decision"} and ctx["remaining_steps"]==17 and len(ctx["execution_history"])==3
        body=xx["receipt"]["response"]
        if body:
            assert xx["model_output"]==body["choices"][0]["message"]["content"]
            z=body["usage"];assert z["total_tokens"]==z["prompt_tokens"]+z["completion_tokens"]
            if xx["fault"]=="native_context_exhausted":assert body["choices"][0]["finish_reason"]=="length" and z["total_tokens"]>=40959
            elif xx["fault"] is None:assert body["choices"][0]["finish_reason"]!="length"
        else:
            assert xx["model_output"] is None and xx["fault"]
            if xx["fault"]=="native_context_exhausted":assert xx["receipt"]["input_tokens"]>=40960
        rebuilt=make_local(qq,xx["model_output"],xx["fault"]);assert rebuilt=={k:v for k,v in ll.items() if k not in ("original_tokens","delivered_tokens")}
        assert xx["status"]==ll["status"] and xx["parsed"]==ll["analysis_only"]
        assert ll["original_tokens"]==lengths[ll["source_sha256"]] and ll["delivered_tokens"]==lengths[ll["selected_content_sha256"]]
        prefix,st,core=pre(t);stat=r["static_ids"];h=r["source"]
        a,b=[ungz(E4/r[k]["file"]) for k in ("A","B")]
        for raw_ep,k,choice in ((a,"A",None),(b,"B",h)):
            ep=raw_ep["episode"];assert tag(ep)==r[k]["episode_sha256"]
            prior.proof4(raw_ep["proof"],core,stat,choice);prior.receipt(ep,stat,[choice or stat[0],stat[1]],core)
        ext=dict(catalog(),**{j["local_id"]:ll["selected_content"]})
        assert j["reuse_B"]==ll["byte_identical_to_full"]
        if j["reuse_B"]:
            d=b;assert e["mode"]=="reused_B" and ROOT/e["file"]==E4/r["B"]["file"] and e["new_cost"]==costs([]) and t not in e_by
            assert p["C_first_request"]==p["B_first_request"]
        else:
            d=ungz(out/e["file"]);ep=d["episode"];assert ep["freeze_id"]==tag(plan) and e["mode"]=="new_local"
            with patch.object(prior,"content",lambda:ext):
                prior.proof4(d["proof"],core,stat,j["local_id"]);prior.receipt(ep,stat,[j["local_id"],stat[1]],core)
            assert e["new_cost"]==ep["new_cost"] and e["new_env_steps"]==ep["new_env_steps"]
            attempts=[]
            for event in e_by[t]:
                if event["kind"]=="reset":attempts.append([])
                else:
                    assert attempts and event["kind"]=="replay_action"
                    attempts[-1].append(event)
            expected=d["proof"]["actual_environment_sha256"]
            assert attempts and len(attempts[-1])==len(expected)
            for events in attempts:
                assert len(events)<=len(expected) and [v["step"] for v in events]==list(range(1,len(events)+1))
                assert [v["receipt_sha256"] for v in events]==expected[:len(events)]
        ep=d["episode"];assert d["proof"]==p["proof"] and tag(ep)==e["episode_sha256"] and e["success"]==int(ep["success"])
        assert p["A_first_request"]==r["A_request"] and p["B_first_request"]==r["B_request"] and p["C_first_request"]==j["C_request_sha256"]
        def first(ep):return (ep["model_calls"][ep["prefix_calls"]:] or ep["refused_requests"])[0]["request"]
        assert first(ep)==replaced(first(b["episode"]),catalog()[h],ll["selected_content"])
    ana=sibling("analyze_results")
    # Even the standard check recomputes outcomes, case group membership and the advancement decision.
    rows=csvrows(out/"task_comparison.csv");m=get(out/"metrics_summary.json")
    for k in ("A","B","C"):assert sum(int(r[k]) for r in rows)==m["arms"][k]["wins"]
    assert all(int(r["C"])-int(r[k])==int(r["C_minus_"+k]) for r in rows for k in ("A","B"))
    assert m["advance"]==(batch=="pilot" and min(m["arms"]["C"]["wins"]-m["arms"][k]["wins"] for k in ("A","B"))>=5)
    if full:
        rows,fb,detail,m2,c=ana.analyze(batch,write=False)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"r.csv";csvout(p,rows);assert fh(p)==fh(out/"task_comparison.csv")
        assert fb==jl(out/"local_experience_feedback.jsonl") and detail==jl(out/"decision_relevance_evidence.jsonl")
        assert same(m2,m) and same(c,get(out/"cost_summary.json"))
    print(f"Verified {batch}: {len(ro)} pre-dispatch requests, original success-source spans, A/B/C receipts, reuse and gate. Full statistics: {full}.",flush=True)
def verify(full):
    from prepare_pilot import make_manifest
    from extract_local_experience import test_parser
    assert inventory()==get(OUT/"release_manifest.json");test_parser()
    subprocess.run([sys.executable,"-E","-u",str(E4.parent/"run.py"),"verify",*(["--full-stats"] if full else [])],cwd=ROOT,check=True)
    f=get(OUT/"design_freeze.json");assert f["start"]==START and all(fh(HERE/k)==v for k,v in f["code"].items())
    for folder,key in ((OUT,"current"),(E4,"previous")):assert all(fh(folder/k)==v for k,v in f[key].items())
    assert f["rules"]==fh(ONE/"final_rules_p1.json") and f["catalog"]==fh(ZERO/"retrieval_catalog.json") and f["pool"]==fh(ZERO/"experience_pool.jsonl")
    assert get(OUT/"model_runtime.json")==get(E4/"model_runtime.json")
    assert make_manifest()==get(OUT/"pilot_manifest.json")
    verify_batch("pilot",full)
    if get(OUT/"metrics_summary.json")["advance"]:verify_batch("reserve",full)
    else:assert not (OUT/"reserve").exists()
    import report5
    def check_report(name,parts):assert (OUT/name).read_bytes()==("\n\n".join(parts)+"\n").encode()
    with patch.object(report5,"save",check_report):report5.render()
if __name__=="__main__":
    if sys.argv[1:]==["seal"]:put(OUT/"release_manifest.json",inventory())
    else:verify("--full-stats" in sys.argv)
