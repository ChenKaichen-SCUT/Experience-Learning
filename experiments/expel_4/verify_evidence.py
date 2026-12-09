"""Portable, read-only verification of native requests, paired branches and exact execution aliases."""
from collections import Counter
import gzip
import json
import re
from shared4 import ONE,OUT,THREE,TWO,content,costs,fh,get,historical,jl,sha,tag,ungz
from prepare_decision_states import summarize
from measure4 import category


def receipt(row,static,expected_ids,source=None):
    ex=content()
    cs=row["model_calls"];refs=row.get("refused_requests",[]);steps=row["trajectory"]
    assert row["calls"]==len(cs) and row["env_steps"]==len(steps)<=20 and row["selected_ids"]==expected_ids
    assert row["path_cost"]==costs(cs,refs) and row["new_cost"]==costs(cs[row["prefix_calls"]:],refs)
    if source is not None:
        assert row["initial"]==source["initial"] and steps[:3]==source["trajectory"] and cs[:row["prefix_calls"]]==source["model_calls"]
        assert row["start_step"]==3 and row["new_env_steps"]==len(steps)-3
    cc=cs+refs
    ids_by_step={i:s for s in steps for i in s["model_call_indices"]}
    used=[]
    for j,s in enumerate(steps,1):
        assert s["step"]==j and s["model_call_indices"] and all(cs[i-1]["step"]==j for i in s["model_call_indices"])
        used.extend(s["model_call_indices"])
        assert isinstance(s["environment"]["won"],bool) and isinstance(s["environment"]["observation"],str)
        assert s["repeated_official_action"]==(j>1 and steps[j-2]["official_action"]==s["official_action"])
    assert used==list(range(1,len(used)+1))
    if len(used)<len(cc): assert row["termination_reason"]=="native_context_exhausted"
    base=dict(model=get(TWO/"model_runtime.json")["model"],stream=False,temperature=0,top_k=1,top_p=1,min_p=0,repeat_penalty=1,seed=42,
              max_tokens=-1,chat_template_kwargs={"enable_thinking":False},stop=["\n","\n\n"])
    manual="\n".join(f"{i}. {r[0]}" for i,r in enumerate(get(ONE/"final_rules_p1.json")["rules"],1))
    for j,c in enumerate(cc):
        req=c["request"];messages=req["messages"]
        assert req==dict(base,messages=messages,cache_prompt=(j>0))
        assert len(messages)==1 and messages[0]["role"]=="user"
        use=static if j<row["prefix_calls"] else expected_ids
        text=messages[0]["content"]
        assert "\n\n".join(ex[h] for h in use) in text
        assert (manual in text)==row["used_rules"]
        if j:
            previous=cs[j-1];old=previous["request"]["messages"][0]["content"]+"\n"+previous["parsed_message"]
            if j in ids_by_step and ids_by_step[j]["model_call_indices"][-1]==j:old+="\n"+ids_by_step[j]["actor_feedback"]
            if j==row["prefix_calls"] and expected_ids!=static:
                assert old.count(ex[static[0]])==1
                old=old.replace(ex[static[0]],ex[expected_ids[0]],1)
            assert old==text,(row["task_id"],j,"actor history")
        if j<len(cs):
            response=c["response"];assert response["usage"]["total_tokens"]==response["usage"]["prompt_tokens"]+response["usage"]["completion_tokens"]
            if c["parsed_type"]!="native_context_exhausted":
                assert response["choices"][0]["finish_reason"]!="length" and isinstance(c["parsed_message"],str)
    if row["next_static_request"] is not None:
        assert row["termination_reason"]=="decision_boundary" and len(steps)==3
        last=cs[-1]
        msg=last["request"]["messages"][0]["content"]+"\n"+last["parsed_message"]+"\n"+steps[-1]["actor_feedback"]
        assert row["next_static_request"]==dict(base,cache_prompt=True,messages=[dict(role="user",content=msg)])
    final=steps[-1]["environment"] if steps else row["initial"]
    assert row["success"]==final["won"]
    why=row["termination_reason"]
    if why=="native_context_exhausted":
        err=row["native_capacity_receipt"]
        assert err and tag(cc[-1]["request"])==err["request_sha256"]
        if err["response"] is not None:
            assert err["response"]["choices"][0]["finish_reason"]=="length" and err["response"]["usage"]["total_tokens"]>=40959
        else: assert err["input_tokens"]>=40960 and "context" in err["error"].lower()
    if why=="repeated_action": assert steps[-1]["repeated_official_action"]
    if why=="max_steps":assert len(steps)==20
    if why=="environment_won":assert final["won"]


def proof4(proof,core,static,chosen):
    assert proof["ok"] and proof["prefix_sha256"]==tag(core) and proof["reset_sha256"]==tag(core["initial"])
    assert proof["game_id"]==core["game_id"]
    assert proof["actions"]==[s["dispatched"] for s in core["trajectory"]]
    assert proof["actual_environment_sha256"]==[tag(s["environment"]) for s in core["trajectory"]]
    assert proof["prefix_request_sha256"]==[tag(c["request"]) for c in core["model_calls"]]
    assert proof["remaining"]==20-len(core["trajectory"]) and proof["actor_next_step"]==proof["env_next_step"]==len(core["trajectory"])+1
    before=core["next_static_request"]
    if before is None:
        assert not proof["reached"] and proof["branch_request_sha256"] is None
    else:
        assert proof["reached"] and proof["static_request_sha256"]==tag(before)
        if chosen:
            ex=content();before=dict(before,messages=[dict(m) for m in before["messages"]]);m=before["messages"][0]
            assert m["content"].count(ex[static[0]])==1;m["content"]=m["content"].replace(ex[static[0]],ex[chosen],1)
        assert tag(before)==proof["branch_request_sha256"]

def learning():
    import random
    from shared4 import seed
    bundle=get(OUT/"decision_state_manifest.json")
    feedback={r["t"]:r for r in jl(OUT/"state_feedback.jsonl")}; proofs={r["target"]:r for r in jl(OUT/"prefix_verification.jsonl")}
    counts=Counter();n=0;nc=0;branch_actions=0;tokens=Counter()
    for t,g,v,r,rr in historical():
        s,core=summarize(r,v,rr)
        at=bundle["states"][t];assert s=={k:w for k,w in at.items() if k!="prefix_file"} and core==ungz(OUT/at["prefix_file"])
        ass=bundle["exploration"].get(t)
        if s["reached"] and v["candidates"]:
            keys=[(z["content"],s["companion_hash"]) for z in v["candidates"]];lo=min(counts[k] for k in keys)
            low=sorted(k for k in keys if counts[k]==lo)
            pick=random.Random(seed(42,"explore",g["game_id"])).choice(low);n+=1
            assert ass==dict(content=pick[0],probability=1/len(low),tied=[k[0] for k in low],counts_before={k[0]:counts[k] for k in keys},order=n)
            counts[pick]+=1
        else: assert ass is None
        p=dict(proofs[t]);del p["target"]
        if not p["ok"]:
            assert t not in feedback;continue
        proof4(p,core,v["static"],ass["content"] if ass else None)
        if not ass:
            assert t not in feedback;continue
        f=feedback[t];ef=f["intervention_episode_ref"];ep=ungz(OUT/ef["file"])
        assert f["state_sha256"]==tag(core) and f["prefix_verification_sha256"]==tag(p) and f["control_episode_ref"]==rr and tag(ep)==ef["episode_sha256"]
        assert f["label"]==category(r["success"],ep["success"]) and f["state_delta"]==int(ep["success"])-int(r["success"])
        assert f["intervention_outcome"]==int(ep["success"]) and f["control_outcome"]==int(r["success"])
        assert f["exploration"]==ass and f["h"]==ass["content"] and f["comp"]==s["companion_hash"]
        receipt(ep,v["static"],[f["h"],v["static"][1]],core);nc+=ep["new_cost"]["requests"]
        assert f["new_cost"]==ep["new_cost"] and f["new_env_steps"]==ep["new_env_steps"]
        tokens.update(ep["new_cost"]);branch_actions+=ep["new_env_steps"]
    assert len(proofs)==262 and n==len(bundle["exploration"])
    cost=get(OUT/"state_feedback_collection_cost.json")
    assert cost["valid_feedback"]==len(feedback) and nc==cost["branch_cost"]["requests"]
    assert dict(tokens)==cost["branch_cost"] and branch_actions==cost["new_branch_actions"]
    assert dict(Counter(f["label"] for f in feedback.values()))==cost["categories"]
    assert cost["per_valid_feedback"]=={k:v/len(feedback) for k,v in tokens.items()}
    assert cost["planned"]==n and cost["continuations"]==len(feedback) and cost["new_complete_attempts"]==0
    assert cost["game_states"]==len(proofs) and cost["invalid_prefix"]==sum(not v["ok"] for v in proofs.values())
    events=jl(OUT/"collection_events.jsonl")
    assert sum(e["kind"]=="replay_action" for e in events)==cost["actual_replayed_actions"]
    assert sum(e["kind"]=="reset" for e in events)==cost["real_environment_resets"]
    if (OUT/"interruption_audit.json").exists():
        a=get(OUT/"interruption_audit.json")
        t=a["target"];label=a["condition"];cut=a["complete_game_events_before_resume"]
        ob=[e for e in events[:cut] if (e["target"],e["condition"])==(t,label)]
        replay=[e for e in events[cut:] if (e["target"],e["condition"])==(t,label)]
        assert ob==a["events_for_incomplete_game_before_resume"]==replay
        assert [e["kind"] for e in ob]==["reset","replay_action","replay_action","replay_action"]
        previous={e["target"] for e in events[:cut] if e["target"]!=t}
        assert len(previous)==a["accepted_games_before_resume"] and len(previous & set(feedback))==a["accepted_branches_before_resume"]
        ep=ungz(OUT/feedback[t]["intervention_episode_ref"]["file"])
        assert ep["condition"]==label and ep["prefix_calls"]+1==a["call_index"]
        raw=gzip.decompress((OUT/a["request_payload_file"]).read_bytes())
        saved=json.loads(raw);first=(ep["model_calls"][ep["prefix_calls"]:] or ep["refused_requests"])[0]["request"]
        assert sha(raw)==a["request_raw_sha256"] and tag(saved)==a["request_sha256"] and first==saved
        assert a["confirmed_suffix_actions_before_resume"]==a["confirmed_suffix_model_responses_before_resume"]==0
        assert a["unreceipted_attempt_tokens"] is None and a["unreceipted_attempt_seconds"] is None
    return len(feedback),nc

def formal():
    states=get(OUT/"test_decision_states.json")["states"]; v=get(OUT/"test_visible_catalog.json")
    ix={(r["t"],r["condition"]):r for r in jl(OUT/"dynamic_evaluation_episodes.jsonl")}
    proofs={(p["t"],p["condition"]):p for p in jl(OUT/"formal_prefix_verification.jsonl")}
    plan=get(OUT/"formal_execution_plan.json"); roster=plan["roster"]; freeze=get(OUT/"formal_freeze.json")
    assert plan["freeze"]==tag(freeze) and set(states)==set(roster)==set(v)
    expected={(t,k) for t,j in roster.items() for k in j["jobs"]};assert set(ix)==expected
    for t,j in roster.items():
        pp=OUT/"test_prefixes"/(t+".json.gz");prefix=ungz(pp);static=v[t]["static"]
        receipt(prefix,static,static);assert prefix["freeze_id"]==tag(freeze)
        s,core=summarize(prefix,v[t],dict(file=pp.relative_to(OUT).as_posix(),episode_sha256=tag(prefix)))
        assert s==states[t] and (prefix["model_calls"] or prefix["refused_requests"])[0]["request"]["cache_prompt"] is False
        assert set(j["aliases"])==set(freeze["arms"]) and set(j["aliases"].values())==set(j["jobs"])
        for k,job in j["jobs"].items():
            item=ix[t,k]; data=ungz(OUT/item["file"]);r=data.get("episode",data);kind=job["kind"]
            assert tag(r)==item["episode_sha256"] and r["freeze_id"]==tag(freeze) and r["game_id"]==s["game_id"] and r["initial"]==prefix["initial"]
            assert item["success"]==int(r["success"]) and item["path_cost"]==r["path_cost"] and item["ending"]==r["termination_reason"]
            assert item["env_steps"]==r["env_steps"] and item["new_env_steps"]==(0 if kind=="terminal_prefix" else r["new_env_steps"])
            assert item["new_cost"]==(costs([]) if kind=="terminal_prefix" else r["new_cost"])
            assert item["arms"]==sorted(a for a,x in j["aliases"].items() if x==k)
            if kind.endswith("suffix"):
                assert job["prefix_sha256"]==tag(core);p=proofs[t,k]
                assert data["proof"]=={x:y for x,y in p.items() if x not in ("t","condition")}
                proof4(p,core,static,job["ids"][0] if kind=="history_suffix" else None)
                assert p["branch_request_sha256"]==job["request_sha256"]
                receipt(r,static,job["ids"],core)
                req=(r["model_calls"][r["prefix_calls"]:] or r["refused_requests"])[0]["request"]
            else:
                receipt(r,static,job["ids"]);req=(r["model_calls"] or r["refused_requests"])[0]["request"]
            assert tag(req)==job["request_sha256"] and job["reset_sha256"]==tag(r["initial"])
            if kind=="whole":
                assert r["used_rules"]==(k!="B0")
                if k=="B2":
                    body=(prefix["model_calls"] or prefix["refused_requests"])[0]["request"]
                    message=body["messages"][0]["content"];ex=content()
                    pair="\n\n".join(ex[h] for h in static)
                    assert message.count(pair)==1
                    assert req==dict(body,messages=[dict(role="user",content=message.replace(pair,"\n\n".join(ex[h] for h in job["ids"]),1))])
            else:assert r["used_rules"]
    return len(ix)
