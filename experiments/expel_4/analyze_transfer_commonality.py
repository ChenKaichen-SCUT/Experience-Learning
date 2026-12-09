"""Census of post-treatment behavior. This program never chooses histories or constructs policy features."""
from collections import Counter,defaultdict
from statistics import mean
from shared4 import OUT,ROOT,THREE,TWO,ZERO,csvrows,dumpjl,get,jl,put,raw_ref,tag


def profile(ep):
    a=[s["official_action"] for s in ep["trajectory"]]
    o=[s["environment"]["observation"] for s in ep["trajectory"]]
    return dict(steps=len(a),duplicate_actions=len(a)-len(set(a)),consecutive_repeats=sum(x==y for x,y in zip(a,a[1:])),
        repeated_observations=len(o)-len(set(o)),literal_no_effect=o.count("Nothing happens."),
        unchanged_visible=sum(x==y for x,y in zip([ep["initial"]["observation"]]+o,o)),ending=ep["termination_reason"])

def analyze():
    feedback=jl(THREE/"experience_feedback.jsonl")
    visible=get(THREE/"visible_tasks.json")
    src={r["trajectory_id"]:r for r in jl(ZERO/"experience_pool.jsonl")}
    preds={(r["t"],r["mode"]):r for r in jl(THREE/"selection_predictions.jsonl") if r["split"] in ("A","B") and r["mode"] in ("1","2")}
    meta=get(TWO/"intervention_manifest.json")["example_metadata"]
    support=__import__("shared4").ungz(THREE/"prediction_support.json.gz")
    by_id={f["feedback_id"]:f for f in feedback}
    pool={}
    last=None
    rows=[]
    for f in feedback:
        t,h,slot=f["target"],f["content_id"],f["slot"]
        if t!=last:
            pool={k:v for k,v in pool.items() if k.suffix!=".gz"}
            last=t
        b,e=(raw_ref(f[k],pool) for k in ("baseline","intervention"))
        assert tag(b)==f["baseline"]["episode_sha256"] and tag(e)==f["intervention"]["episode_sha256"]
        bs,es=b["trajectory"],e["trajectory"]
        first_diff=next((i for i,(a,c) in enumerate(zip(bs,es),1) if a["official_action"]!=c["official_action"] or a["environment"]["observation"]!=c["environment"]["observation"]),None)
        if first_diff is None and len(bs)!=len(es): first_diff=min(len(bs),len(es))+1
        p=preds[t,str(slot)]
        score=next(z for z in p["scores"] if z["h"]==h)
        on=bool(slot==1 and p["actions"]["G4F"][0]==h)
        refused=on and p["actions"]["G4R"][0] is None
        shares=[by_id[x]["outcome_pair"] for x in support[p["split"]]["support"][score["support"]]] if score else []
        src_obs=[z["observation"] for z in src[h]["trajectory"] if z["observation"] is not None]
        rs=dict(id=f["feedback_id"],t=t,slot=slot,h=h,companion=f["companion_id"],game_id=f["game_id"],visible_text_key=f["visible_sha256"],
            baseline_ref=f["baseline"],intervention_ref=f["intervention"],category=f["outcome_pair"],delta=f["delta"],G4_forced_slot1=on,
            G4_refused_slot1=refused,avoided_harm=refused and f["delta"]==-1,missed_gain=refused and f["delta"]==1,
            pre=dict(source_steps=meta[h]["env_steps"],source_rendered_tokens=meta[h]["rendered_tokens"],source_repeated_actions=meta[h]["repeated_action_occurrences"],
                source_repeated_observations=len(src_obs)-len(set(src_obs)),source_no_effect=meta[h]["no_effect_feedback"],
                target_source_distance=next(v["distance"] for v in visible[t]["candidates"] if v["content"]==h),
                visible_task_chars=len(visible[t]["description"]),target_observation_chars=len(visible[t]["initial"]),
                historical_use_nearest_distance=score["nearest_d"],learned_support=score["n"] if score else None,nearest_feedback_id=score["nearest_id"] if score else None,
                nearest_category=by_id[score["nearest_id"]]["outcome_pair"] if score else None,learning_category_counts=dict(Counter(shares))),
            post=dict(static=profile(b),history=profile(e),first_action_changed=bool(bs and es and bs[0]["official_action"]!=es[0]["official_action"]),
                first_output_changed=b["model_calls"][0]["parsed_message"]!=e["model_calls"][0]["parsed_message"] if b["model_calls"] and e["model_calls"] else None,
                first_behavior_divergence_step=first_diff))
        rows.append(rs)
    dumpjl(OUT/"transfer_case_evidence.jsonl",rows)
    sets={"all":rows,"G4F":[r for r in rows if r["G4_forced_slot1"]],"avoided":[r for r in rows if r["avoided_harm"]],"missed":[r for r in rows if r["missed_gain"]]}
    result={}
    for k,rs in sets.items():
        by={}
        for y in ("gain","loss","both_win","both_fail"):
            group=[r for r in rs if r["category"]==y]
            if not group: continue
            div=[r["post"]["first_behavior_divergence_step"] for r in group if r["post"]["first_behavior_divergence_step"] is not None]
            by[y]=dict(n=len(group),distinct_games=len({r["t"] for r in group}),source_contents=len({r["h"] for r in group}),
                mean_source_steps=mean(r["pre"]["source_steps"] for r in group),mean_source_distance=mean(r["pre"]["target_source_distance"] for r in group),
                pre_means={k:mean(r["pre"][k] for r in group) for k in ("source_rendered_tokens","source_repeated_actions","source_repeated_observations","source_no_effect","visible_task_chars","historical_use_nearest_distance","learned_support")},
                training_feedback_disagrees=sum(len(r["pre"]["learning_category_counts"])>1 for r in group),
                nearest_category_counts=dict(Counter(r["pre"]["nearest_category"] for r in group)),
                first_action_changed=sum(r["post"]["first_action_changed"] for r in group),behavior_diverged=len(div),mean_first_divergence=mean(div) if div else None,
                mean_history_minus_static={key:mean(r["post"]["history"][key]-r["post"]["static"][key] for r in group) for key in ("duplicate_actions","literal_no_effect","unchanged_visible","steps")})
        result[k]=by
    assert len(rows)==1604 and [result["G4F"][y]["n"] for y in ("gain","loss")]==[19,51]
    assert [len(sets[k]) for k in ("avoided","missed")]==[37,11]
    put(OUT/"transfer_commonality_statistics.json",dict(groups=result,by_content={h:dict(Counter(r["category"] for r in rows if r["h"]==h)) for h in sorted({r["h"] for r in rows})},
        visibility="pre = source and visible target or train facts; post = descriptive execution only. Conditional delta needs both receipts."))
    print("Complete evidence census",len(rows),flush=True)

if __name__=="__main__": analyze()
