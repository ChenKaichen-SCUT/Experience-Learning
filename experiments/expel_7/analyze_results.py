"""Join blind forecasts with held-out records only after all 9 predictive models have finished."""
from common7 import *
from evaluate_predictions import checkfreeze,load,summarize,cases,DIRS,MODES
from evaluate_candidate_pairs import candidates,same_action
from evaluate_terminal import evaluate
def analyze(write=False):
    from threadpoolctl import threadpool_limits
    checkfreeze();T={r["transition_id"]:r for r in lines(OUT/"transition_dataset.jsonl.gz")};Eps=lines(OUT/"source_episode_index.jsonl.gz");tick=time.perf_counter()
    M={};ca={};sa={};ex={};gam=[];a_rows=[];p_rows=[];pc=[];pg=[];probs={}
    with threadpool_limits(2):
        for n in DIRS:
            ys,Y,F=load(n);M[n],row=summarize(n,ys,Y,F);gam.extend(row);ex[n]=dict(forecasts=cases(n,ys,Y,F,T))
            sa[n],row,cases2=same_action(n,ys,F,T);a_rows.extend(row);ex[n]["same_action"]=cases2
            ca[n],row,table,pergame=candidates(n,ys,Y,F,T);p_rows.extend(row);pc.extend(table);pg.extend(pergame)
            for m in MODES:
                for i,y in enumerate(ys):probs[n,m,y["input_id"]]=float(F[m][0][i])
    term,trows=evaluate(lines(E[6]/"decision_contrast_catalog.jsonl"),Eps,T,probs)
    def gain(n):return ca[n]["gains"]["M2-M0"]["effect"]
    def brier(n):return M[n]["gains"]["M2-M0"]["brier"]
    N="UV_N";q=ca[N]["methods"]["M2"]["effect"]["game_equal"];a=brier(N);b=gain(N)
    gates=dict(N_probability_error=a["mean"]>0 and a["ci95"][0]>0,N_order_at_least_60_and_above_chance=bool(q["games"] and q["mean"]>=.60 and q["ci95"][0]>.5),N_order_above_M0=bool(b["games"] and b["mean"]>0),no_clear_development_reversal=all(gain(n)["games"] and min(gain(n)["ci95"][1],brier(n)["ci95"][1])>=0 for n in ("U_V","V_U")))
    metrics=dict(splits=M,same_action=sa,candidates=ca,terminal=term,gates=gates,advance_to_design=all(gates.values()),environment_experiments_authorized=False)
    out=dict(metrics_summary=metrics,diagnostic_cases=ex);mult=dict(candidate_effect_pairs=p_rows,terminal_contrast_results=trows);tables=dict(game_metrics=gam,same_action_context_comparison=a_rows,candidate_pair_results=pc,candidate_game_metrics=pg)
    if write:
        for name,x in out.items():put(OUT/(name+".json"),x)
        for name,rs in mult.items():gzrows(OUT/(name+".jsonl.gz"),rs)
        for name,rs in tables.items():csvout(OUT/(name+".csv"),rs)
        put(WORK/"evaluation_time.json",time.perf_counter()-tick)
    return out,mult,tables
if __name__=="__main__":m=analyze(True)[0]["metrics_summary"];print("Offline evaluation",m["gates"],flush=True)
