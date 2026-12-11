"""Reconstruct all admitted games, native decisions, real feedback, endpoints, costs and source receipts."""
import ast
import base64
from common13b import *
from checkpoint13b import checkpoint
from verify_cohort13b import verify as cohort
from verify_paths13 import verify_paths
from analysis13b import diagnostics,costs,parent,opening_rows
from source_audit13 import compute as verify_sources

def evidence_vectors():
    vectors=lines(OUT/"online_embeddings.jsonl.gz")
    events=lines(OUT/"encoding_events.jsonl")
    keys=[k for e in events for k in e["keys"]]
    assert len(keys)==len(set(keys))==len(vectors) and set(keys)=={v["key"] for v in vectors}
    for v in vectors:
        data=base64.b64decode(v["f32"]);m=v["metadata"];parts=m["chunk_sizes"]
        assert len(data)==3072 and sha(data)==v["vector_sha256"] and th(v["text"])==v["key"]
        assert sum(parts)==m["content_tokens"] and max(parts)<=382 and all(k==382 for k in parts[:-1])
    return len(keys)

def capacity_receipts():
    source=E[0].parent/"capacity.py"
    assert git("rev-parse",PARENT_REVISION+":"+rel(source))==git("hash-object",str(source))
    node=next(n for n in ast.parse(source.read_bytes()).body if getattr(n,"name","")=="confirmed_boundary")
    scope={"CONTEXT":40960}
    exec(compile(ast.Module([node],[]),str(source),"exec"),scope)
    checked=[]
    for g in games():
        for arm in ARMS:
            ep=unz(episode_path(g["task_id"],arm))
            err=ep["native_capacity_receipt"]
            assert (err is not None)==(ep["termination_reason"]=="native_context_exhausted")
            if err is None:continue
            assert scope["confirmed_boundary"](err) and not ep["success"]
            if err["response"] is None:
                item=ep["refused_requests"][-1]
                assert item["receipt"]==err
            else:
                item=ep["base_calls"][-1]
                assert item["parsed_type"]=="native_context_exhausted" and item["response"]==err["response"]
            assert tag(item["request"])==err["request_sha256"] and item["request"]["max_tokens"]==-1
            checked.append((g["task_id"],arm))
    return checked

def check_paired_reference():
    old_rows=csvrows(E[11]/"task_comparison.csv")
    sample=[{k:int(row[k]) for k in ("A_won","B_won")} for row in old_rows]
    calculated=parent.aggregate_pair(sample,"A","B")
    reference=get(E[11]/"metrics_summary.json")["paired"]
    fields={"paired_95":"paired_95_interval","both_won":"both_success","both_failed":"both_fail","delta":"delta",
            "exact_two_sided_McNemar":"exact_two_sided_McNemar","rescue":"rescue","harm":"harm","net":"net"}
    assert len(sample)==32 and all(calculated[k]==reference[v] for k,v in fields.items())

def verify(full=True):
    check_paired_reference()
    assert checkpoint(remote=False)==get(OUT/"checkpoint_manifest.json")
    cv=cohort()
    for name in ("historical_joint_replay","predictor_regression","retrieval_regression","integration_protocol_tests"):
        assert get(OUT/(name+".json"))==get(OLD/(name+".json"))
    freeze=check_stage("formal_evaluation_freeze")
    assert freeze["design"]==design() and fh(OUT/"model_runtime.json")==freeze["runtime_hash"]==fh(E[11]/"model_runtime.json")
    assert (freeze["games"],freeze["registered_paths"])==(32,96)
    paths=verify_paths()
    assert paths["real_paths"]==96 and paths["recomputed_risks"]>0
    parent.HERE=STUDY
    tasks,episodes,rows,forks,matches,displayed,candidates,cal,metrics=parent.build()
    assert len(episodes)==96 and len(tasks)==32 and len(forks)==96 and metrics["evaluable"]
    for k,expected in (("candidate_statistics",candidates),("risk_calibration",cal),("metrics_summary",metrics)):
        assert get(OUT/(k+".json"))==expected,k
    assert lines(OUT/"execution_episodes.jsonl")==episodes
    assert [{k:str(v) for k,v in row.items()} for row in tasks]==csvrows(OUT/"task_comparison.csv")
    assert [{k:str(v) for k,v in row.items()} for row in opening_rows(tasks,metrics)]==csvrows(OUT/"opening_sensitivity.csv")
    failed,cases,stats=diagnostics(tasks,rows,forks,matches)
    assert get(OUT/"diagnostic_summary.json")==stats
    for name,data in (("decision_trace",rows),("first_divergence_evidence",forks),("matched_BC_candidates",matches),
                      ("retrieved_evidence",displayed),("failure_observations",failed),("discordant_case_evidence",cases)):
        assert lines(OUT/(name+".jsonl.gz"))==data,name
    native=costs()
    assert native==get(OUT/"cost_summary.json") and native["formal_resets"]==96 and native["actual_actions"]==len(rows) and native["screening_resets"]==0
    assert paths["base_logical_requests"]==native["logical_base"]["requests"] and paths["candidate_requests"]==native["physical_candidates"]["requests"]
    assert paths["retrievals"]==len([r for r in displayed if r["sources"]]) and evidence_vectors()==native["native_new_MPNet_texts"]
    raw_sources=verify_sources()
    registered={g["game_id"] for g in games()}
    for rec in displayed:
        for source in rec["sources"]:assert source["source_game_id"] not in registered
    if full:
        from release13b import check
        check()
    result=dict(parent_primary_evaluable=False,inventory=cv["inventory"],reset_receipts=cv["prior_reset_receipts"],eligible=cv["eligible"],
            games=len(tasks),paths=paths,physical_Qwen=native["physical_Qwen_requests"],actual_actions=len(rows),
            audited_choices=raw_sources["unique_retrieved_choices"],raw_source_episodes=raw_sources["distinct_raw_episodes"],
            confirmed_native_capacity_terminals=len(capacity_receipts()),wins={a:metrics["arms"][a]["wins"] for a in ARMS})
    print(json.dumps(result,sort_keys=True),flush=True)
    return result

if __name__=="__main__":verify("--pre-release" not in sys.argv)
