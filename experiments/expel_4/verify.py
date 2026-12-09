"""Verify histories, sparse labels, isolated predictions and every archived independent path."""
from collections import Counter
import importlib.util
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from shared4 import HERE,ONE,OUT,ROOT,START,TWO,csvout,fh,get,jl,put,tag,ungz

def listfiles():
    return ({p.name:fh(p) for p in sorted(HERE.iterdir()) if p.is_file()},
        {p.relative_to(OUT).as_posix():fh(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p!=OUT/"release_manifest.json"})

def seal():
    code,files=listfiles()
    put(OUT/"release_manifest.json",dict(start=START,source_files=code,files=files))

def module(name):
    spec=importlib.util.spec_from_file_location("expel4_"+name,HERE/(name+".py"))
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def same(a,b):
    if isinstance(a,dict):
        return {str(k) for k in a}==set(b) and all(same(v,b[str(k)]) for k,v in a.items())
    if isinstance(a,(tuple,list)): return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b,strict=True))
    if isinstance(a,float):return math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-10)
    return a==b

def check_json(p,v):assert same(v,get(p)),p
def test(full_stats=False):
    code,files=listfiles();assert get(OUT/"release_manifest.json")==dict(start=START,source_files=code,files=files)
    subprocess.run([sys.executable,"-E","-u",str(HERE.parent/"expel_3"/"run.py"),"verify",*(["--full-stats"] if full_stats else [])],cwd=ROOT,check=True)
    from cohort_witness import verify as cohort
    from verify_evidence import learning,formal
    from verify_predictions import old_predictions,geom,state_predictions
    cohort()
    for k in ("collection_freeze.json","formal_freeze.json"):
        fr=get(OUT/k)
        assert all(fh(HERE/f)==h for f,h in fr["code"].items())
        assert all(fh(OUT/f)==h for f,h in fr.get("inputs",fr.get("data",{})).items())
    assert get(OUT/"model_runtime.json")==get(TWO/"model_runtime.json") and len(get(ONE/"final_rules_p1.json")["rules"])==17
    old_predictions();old=geom("learning");geom("test",old);state_predictions()
    feedback,calls=learning(); conditions=formal()
    ana=module("analyze_results");tids,rows,by,observed,choices,eps=ana.build()
    st=get(OUT/"metrics_summary.json")
    assert len(tids)==st["n"]==128 and set(tids)==set(choices)
    for a,z in st["arms"].items():
        rr=[by[t,a] for t in tids]
        assert z["wins"]==sum(r["success"] for r in rr) and z["used"]==sum(r["used"] for r in rr)
        assert z["gains"]==sum(r["delta_static"]==1 for r in rr) and z["losses"]==sum(r["delta_static"]==-1 for r in rr)
        assert all(n==sum(r[k] for r in rr) for k,n in z["deployment_cost"].items())
    for a,b in ana.PAIRS:
        p=st["paired"][a+"-"+b]
        d=[by[t,a]["success"]-by[t,b]["success"] for t in tids];x,y=d.count(1),d.count(-1)
        assert p["n"]==len(tids) and math.isclose(p["difference_pp"],100*sum(d)/len(d),abs_tol=1e-10)
        assert p["mcnemar_exact"]==min(1.,2*sum(math.comb(x+y,i) for i in range(min(x,y)+1))/2**(x+y))
    from analyze_transfer_commonality import analyze as census
    from local_feedback_selection import score
    import diagnose_states
    import failure_evidence
    with patch.object(failure_evidence,"put",check_json):
        failure_evidence.summarize()
    with tempfile.TemporaryDirectory() as tmp:
        def ccheck(p,rs):
            dest=Path(tmp)/p.name;csvout(dest,rs);assert fh(dest)==fh(p),p
        with patch("analyze_transfer_commonality.put",check_json),patch("analyze_transfer_commonality.dumpjl",lambda p,rs:check_lines(p,rs)):
            census()
        with patch("local_feedback_selection.put",check_json),patch("local_feedback_selection.csvout",ccheck):
            score()
        ccheck(OUT/"task_comparison.csv",rows)
        if full_stats:
            with patch.object(ana,"csvout",ccheck),patch.object(ana,"put",check_json):
                ana.analyze()
    # Recalculate sparse diagnostics without rewriting the sealed query bundles.
    def check_bundle(p,v):assert v==ungz(p),p
    with patch.object(diagnose_states,"gz",check_bundle),patch.object(diagnose_states,"fix",check_json),patch.object(diagnose_states,"put",check_json):
        diagnose_states.diagnose()
    def check_report(filename,sections):
        assert (OUT/filename).read_bytes()==("\n\n".join(s.strip() for s in sections)+"\n").encode(),filename
    import report4,final_report,failure_report
    for report,func in ((report4,report4.pre),(failure_report,failure_report.render),(final_report,final_report.render)):
        with patch.object(report,"write",check_report):func()
    print(f"Verified full HTTP chains, real prefix receipts and outcomes for {feedback} learning branches ({calls} requests) and {conditions} independent conditions. Reconstructed 25 isolated prediction packets, matched refusal mask and {len(rows)} paired game-policy rows.",flush=True)
    if full_stats: print("Recomputed all paired game and visible-text bootstrap intervals.",flush=True)

def check_lines(p,rs):assert rs==jl(p),p

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:seal()
    else:test("--full-stats" in sys.argv)
