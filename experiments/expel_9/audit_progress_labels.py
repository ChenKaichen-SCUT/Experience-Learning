"""Phase C before learning. No outcome is imputed when removing or partitioning witnesses."""
from collections import Counter,defaultdict
import time
from common9 import *

def order(a,b):return None if not a or not b else int(b[0]["length"]>a[0]["length"])-int(b[0]["length"]<a[0]["length"])
def category(first,new):
    if new is None:return "unknown"
    if first==new:return "same"
    if new==0:return "became_tie"
    if first==0:return "tie_resolved"
    return "reversed"
def stability(r):
    a,b=[r[k]["success_witnesses"] for k in "AB"];ref=order(a,b)
    if ref is None:return None
    def half(ls,n):return [w for w in ls if int(tag([42,w["path_id"]]),16)%2==n]
    h0=order(half(a,0),half(b,0));h1=order(half(a,1),half(b,1))
    return dict(pair_id=r["pair_id"],t=r["t"],game_id=r["game_id"],count_A=len(a),count_B=len(b),
        original_sign=ref,both_single=len(a)==len(b)==1,both_repeated=min(len(a),len(b))>=2,
        strictly_disjoint_ranges=a[-1]["length"]<b[0]["length"] or b[-1]["length"]<a[0]["length"],
        remove_A=category(ref,order(a[1:],b)),remove_B=category(ref,order(a,b[1:])),
        remove_both=category(ref,order(a[1:],b[1:])),half_0=h0,half_1=h1,
        split_half_status="unknown" if h0 is None or h1 is None else "both_tie" if h0==h1==0 else
            "strict_agreement" if h0==h1 else "one_tie" if h0*h1==0 else "reversed")
def stab_summary(xs):
    def one(x):
        return dict(pairs=len(x),games=len({v["game_id"] for v in x}),both_single=sum(z["both_single"] for z in x),
            both_repeated=sum(z["both_repeated"] for z in x),strictly_disjoint_ranges=sum(z["strictly_disjoint_ranges"] for z in x),
            removal={k:dict(Counter(z[k] for z in x)) for k in ("remove_A","remove_B","remove_both")},
            split_halves=dict(Counter(z["split_half_status"] for z in x)))
    return dict(all_double_witness=one(xs),original_unequal=one([z for z in xs if z["original_sign"]]))
def counts(ns,edges,ps):
    games={n["game_id"] for n in ns};finite=[n for n in ns if n["distance"] is not None]
    both=[r for r in ps if r["relative_progress_A_B"] is not None];un=[r for r in both if r["relative_progress_A_B"]]
    ed=[e for e in edges if e["progress_delta"] is not None]
    def g(rs):return len({r["game_id"] for r in rs})
    return dict(games=len(games),states=len(ns),states_finite=len(finite),states_unknown=len(ns)-len(finite),
        finite_state_fraction=len(finite)/len(ns),games_with_finite=g(finite),games_without_any_witness=len(games)-g(finite),
        confirmed_success_anchors=sum(n["distance"]==0 for n in finite),finite_nonterminal=sum(not n["environment_terminal"] for n in finite),
        finite_also_on_failure_paths=sum(n["failure_path_count"]>0 for n in finite),
        actions=len(edges),actions_finite=len(ed),actions_unknown=len(edges)-len(ed),
        delta_histogram=dict(sorted(Counter(e["progress_delta"] for e in ed).items())),
        positive=sum(e["progress_delta"]>0 for e in ed),zero=sum(e["progress_delta"]==0 for e in ed),
        negative=sum(e["progress_delta"]<0 for e in ed),no_effect_with_plus_one=sum(e["no_effect"] and e["progress_delta"]==1 for e in ed),
        candidate_pairs=len(ps),both_witnessed=len(both),games_both_witnessed=g(both),ties=len(both)-len(un),unequal=len(un),games_unequal=g(un),
        strata={k:dict(both=sum(r["feedback_stratum"]==k for r in both),unequal=sum(r["feedback_stratum"]==k for r in un),
                       unequal_games=g([r for r in un if r["feedback_stratum"]==k])) for k in ("both_other","both_no_effect","different")})
def audit():
    tic=time.perf_counter(); ns=lines(OUT/"state_distance_labels.jsonl.gz");es=lines(OUT/"transition_progress_labels.jsonl.gz")
    ps=lines(OUT/"progress_candidate_pairs.jsonl.gz"); st=[v for r in ps if (v:=stability(r)) is not None]
    def sub(rows,c):return [r for r in rows if r["t"].startswith(c)]
    d={c:counts(sub(ns,c),sub(es,c),sub(ps,c)) for c in ("","U","V","N")}
    bygame={c:counts(sub(ns,c),sub(es,c),sub(ps,c)) for c in sorted({n["t"] for n in ns})}
    paths=lines(OUT/"witness_paths.jsonl.gz")
    summary=dict(all=d.pop(""),cohorts=d,source_receipts=len({q["episode_hash"] for p in paths for q in p["source_receipt_refs"]}),complete_paths=len(paths),
        by_game=bygame)
    plans=get(E7/"split_manifest.json")["plans"]; train={}
    for s in SPLITS:
        gs=set(plans[s]["train_games"]);x=[p for p in ps if p["game_id"] in gs and p["relative_progress_A_B"] is not None]
        train[s]=dict(finite_pairs=len(x),unequal=sum(bool(q["relative_progress_A_B"]) for q in x))
    n=d["N"]; passed=n["games_unequal"]>=25 and n["strata"]["both_other"]["unequal_games"]>=15 and all(x["unequal"] for x in train.values())
    summary["phase_C"]=dict(training_permitted=bool(passed),main_unequal_games=n["games_unequal"],
        main_both_other_unequal_games=n["strata"]["both_other"]["unequal_games"],training_pair_coverage=train)
    put(OUT/"progress_dataset_summary.json",summary)
    put(OUT/"progress_label_stability.json",dict(all=stab_summary(st),cohorts={c:stab_summary(sub(st,c)) for c in "UVN"}))
    gzrows(OUT/"witness_sensitivity.jsonl.gz",st)
    return time.perf_counter()-tic
if __name__=="__main__":put(OUT/"costs/phase_c.json",dict(seconds=audit()))
