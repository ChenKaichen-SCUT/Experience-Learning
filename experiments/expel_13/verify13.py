"""Fresh-checkout audit of the identity denominator, historical regressions, and actual formal endpoints."""
from common13 import *
from verify_cohort13 import audit as cohort_audit
from catalog_audit13 import verify_index
from checkpoint13 import calculate
from milestones13 import calculate as milestone_hashes
from verify_paths13 import verify_paths
from regression13 import regress
from analyze13 import build
from costs13 import compute as costs
from source_audit13 import compute as sources
from opening_witnesses13 import build as opening_witnesses

def main(full=True):
    saved=get(OUT/"checkpoint_manifest.json")
    assert milestone_hashes()==get(OUT/"milestone_source_hashes.json")
    calc=calculate()
    assert calc=={k:v for k,v in saved.items() if k!="remote_refs"}
    for t,v in calc["tags"].items():
        assert saved["remote_refs"]["refs/tags/"+t]==v["tag_object"]
        assert saved["remote_refs"]["refs/tags/"+t+"^{}"]==v["commit"]
        phase=t.split("-")[1]
        assert not git("diff","--name-only",v["commit"],"HEAD","--","experiments/expel_"+phase)
    assert cohort_audit()==get(OUT/"coverage_diagnostics.json")
    assert opening_witnesses()==lines(OUT/"opening_overlap_witnesses.jsonl.gz")
    catalogue=verify_index()
    p,r,i=regress()
    assert p==get(OUT/"predictor_regression.json") and r==get(OUT/"retrieval_regression.json")
    integration=get(OUT/"integration_protocol_tests.json")
    assert i=={k:v for k,v in integration.items() if k!="native"} and integration["native"]["native_historical_tests"]==17
    old=get(OUT/"historical_joint_replay.json")
    archived=lines(E[12]/"controlled_execution_episodes.jsonl")
    for arm,orig in (("B","G0"),("C","G1")):
        wins=sorted(v["t"] for v in archived if v["arm"]==orig and v["t"] in integration["accepted"][arm] and v["success"])
        assert wins==old["wins_on_selected_archived_branches"][arm]
    actual=verify_paths()
    tasks,eps,rows,forks,matches,evid,cs,cal,m=build()
    for name,value in [("candidate_statistics",cs),("risk_calibration",cal),("metrics_summary",m),("cost_summary",costs())]:
        assert value==get(OUT/(name+".json")),name
    raw_pairs=[("decision_trace",rows),("first_divergence_evidence",forks),("matched_BC_candidates",matches),("retrieved_evidence",evid)]
    for name,value in raw_pairs:assert value==lines(OUT/(name+".jsonl.gz"))
    assert eps==lines(OUT/"execution_episodes.jsonl") and [{k:str(v) for k,v in q.items()} for q in tasks]==csvrows(OUT/"task_comparison.csv")
    provenance=sources()
    if not games():
        assert m["evaluable"] is False and m["numerical_gate_met"] is None
        assert all(v["rate"] is None for v in m["arms"].values())
        assert all(v["delta"] is v["paired_95"] is v["exact_two_sided_McNemar"] is None for v in m["pairs"].values())
        cost=get(OUT/"cost_summary.json")
        assert (cost["formal_resets"],cost["actual_actions"],cost["physical_Qwen_requests"])==(0,0,0)
    if full:
        release=get(OUT/"release_manifest.json")
        check_files(release["files"])
        assert set(release["files"])=={rel(p) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=OUT/"release_manifest.json"}
        assert all(p.startswith("experiments/expel_13/") for p in git("diff","--name-only",BASE,"HEAD").splitlines())
        prev=BASE
        for stage in release["stages"]:
            h=stage["commit"]
            git("merge-base","--is-ancestor",prev,h)
            git("merge-base","--is-ancestor",h,"HEAD")
            for name in stage["files"]:assert git("rev-parse",h+":"+name)==git("hash-object",str(ROOT/name))
            prev=h
    print(json.dumps(dict(verified_catalog=catalogue,verified_screen=cohort_audit()["reset_verified"],registered_games=len(games()),formal=actual,
        archived_M2=p["historical_M2_regression"]["conditions"],archived_retrievals=r["archived_queries"],archived_requests=r["verified_requests"],
        historical_B_replacements=len(i["accepted"]["B"]),historical_C_replacements=len(i["accepted"]["C"]),
        audited_formal_historical_choices=provenance["unique_retrieved_choices"],primary_evaluable=m["evaluable"]),sort_keys=True),flush=True)

if __name__=="__main__":main("--pre-release" not in sys.argv)
