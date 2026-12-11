"""Reconstruct native requests and observed environment transitions, including the action actually selected."""
import __future__
import re
import numpy as np
from common13 import *
from continuation_policy import visible
from online_joint import Risk13, Retriever, messages, parsed
from threadpoolctl import threadpool_limits

def verify_paths():
    formal=check_stage("formal_evaluation_freeze")
    outcome=check_stage("outcome_freeze")
    assert outcome["formal_freeze"]==fh(OUT/"formal_evaluation_freeze.json") and outcome["count"]==formal["registered_paths"]==len(games())*3
    diagnostic=check_stage("diagnostic_freeze")
    assert diagnostic["outcome_sha256"]==fh(OUT/"outcome_freeze.json")
    witness=get(E[6]/"native_adapter_witness.json")
    reference=get(OUT/"native_replay_reference.json")
    parse,canon=commands()
    scope={"re":re}
    exec(reference["process_observation"],scope)
    exec(compile(witness["sources"]["world"],"<native world step>","exec",flags=__future__.annotations.compiler_flag),scope)
    class ReplayWorld:
        curr_step=1;last_action=None;terminated=False;truncated=False;reward=False
        def is_truncated(self):return self.curr_step>20
        def is_terminated(self):return self.terminated
        def alfworld_run(self,action):
            row=self.current
            assert (action,canon(action)[1])==(row["official_action"],row["dispatched"])
            reply=row["environment"]
            return scope["process_observation"](reply["observation"]),reply["won"],reply["done"]
    resets=unz(OUT/"new_resets.json.gz")
    ar={(r["t"],r["step"]):r for r in stream(OUT/"A_posthoc_risks.jsonl.gz")}
    risk=Risk13("verify",offline=True)
    retr=Retriever(risk.bank)
    forecasts=[];base_calls=0;candidate_calls=0;retrievals=0
    for cfg in reference["static"].values():
        path=ROOT/cfg["source"];assert fh(path)==cfg["source_file_sha256"]
        original=unz(path);receipt=original.get("episode",original)["model_calls"][0]["request"]
        assert receipt["messages"]==[{"role":"user","content":cfg["instruction_prefix"]+cfg["source_initial_task"]}]
    def msg(value):return {"role":"user","content":value}
    for g in games():
        t=g["task_id"];cfg=reference["static"][g["task_type"]];static=cfg["instruction_prefix"]+g["official_task"]
        for arm in ARMS:
            ep=unz(episode_path(t,arm));world=ReplayWorld();txt=static;at=0;prefix=[]
            assert ep["first_base_prompt"]==static and ep["arm"]==arm and ep["freeze"]==tag(formal)
            assert ep["game_id"]==g["game_id"] and ep["initial"]==resets[t] and tag(resets[t])==g["reset_sha256"]
            def expected():return dict(cfg["request_config"],messages=[msg(txt)],cache_prompt=bool(at))
            for step in ep["trajectory"]:
                n=world.curr_step;assert n==step["step"] and not(world.terminated or world.is_truncated() or prefix and prefix[-1]["environment"]["done"])
                state=visible(ep["initial"],prefix);indices=step["model_call_indices"]
                assert indices==list(range(at+1,at+1+len(indices))) and 1<=len(indices)<=3
                original=None;thoughts=[]
                for j,_ in enumerate(indices):
                    call=ep["base_calls"][at]
                    assert call["request"]==expected() and call["step"]==n
                    body=call["response"]["choices"][0]
                    assert body["finish_reason"]!="length"
                    m,kind,other=parse(body["message"]["content"].strip().replace("\n",""),n,False)
                    assert (m.content,kind)==(call["parsed_message"],call["parsed_type"])
                    if kind=="thought":thoughts.append(m.content)
                    else:
                        assert j==len(indices)-1
                        original=other["action"]
                    previous=txt;txt+="\n"+m.content;at+=1
                if original is None:
                    assert len(indices)==3
                    original="N/A"
                command=canon(original)[1];final=original
                if arm=="A":
                    assert not ep["decisions"]
                    d=ar[t,n]
                    assert d["input_sha256"]==tag([state,command]) and d["action"]==command and d["feature_version"]==risk.version
                    if d["risk"] is not None:forecasts.append((risk.ref(state,command),d["risk"]))
                else:
                    d=ep["decisions"][n-1]
                    ready={k:v for k,v in d.items() if k!="ready_file_sha256"}
                    assert sha((json.dumps(ready,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode())==d["ready_file_sha256"]
                    assert d["visible_state_before"]==state and d["original_action"]==original and d["original_dispatched_action"]==command
                    assert d["original_input_sha256"]==tag([state,command]) and d["risk_model_sha256"]==PARAM_SHA and d["feature_version"]==risk.version
                    staged=[msg(previous),msg(m.content)]
                    assert tag(staged)==d["original_staged_history_sha256"]
                    p0=d["original_risk"];p1=d["alternative_risk"];alt=d["alternative"]
                    if p0 is not None:forecasts.append((risk.ref(state,command),p0))
                    trigger=p0 is not None and p0>=.5
                    assert trigger==d["intervention_triggered"]==(alt is not None)
                    valid=False
                    if alt and alt.get("request"):
                        sources=retr.recall(state) if arm=="C" else []
                        retrievals+=int(arm=="C")
                        assert alt["sources"]==sources
                        packet=dict(static=static,state=state,original_proposal=original,current_reasoning=thoughts)
                        req=dict(cfg["request_config"],messages=messages(packet,[s["evidence"] for s in sources]),cache_prompt=False)
                        assert req==alt["request"] and tag(req)==alt["request_sha256"]==alt["receipt"]["request_sha256"]
                        actual=parsed(alt["receipt"],original,n,parse,canon)
                        assert tag(alt["receipt"].get("response"))==alt["response_sha256"] and (actual["parsed"],actual["candidate_dispatch"],actual["parse_status"])==(alt["parsed"],alt["dispatch"],alt["reason"])
                        valid=actual["valid_distinct"];assert valid==alt["usable"];candidate_calls+=1
                    if p1 is not None:
                        assert valid and d["alternative_input_sha256"]==tag([state,alt["dispatch"]])
                        forecasts.append((risk.ref(state,alt["dispatch"]),p1));assert d["risk_reduction"]==p0-p1
                    accept=bool(valid and p1 is not None and p1<.5 and p0-p1>=.2)
                    assert accept==d["replacement_accepted"]
                    if accept:
                        final=alt["parsed"];new=msg("> "+alt["dispatch"])
                        if kind=="action":staged[-1]=new;txt=previous+"\n"+new["content"]
                        else:staged.append(new);txt+="\n"+new["content"]
                    assert tag(staged)==d["final_staged_history_sha256"] and canon(final)==(d["final_official_action"],d["final_dispatched_action"])
                prev=world.last_action;world.current=step
                display=scope["step"](world,final)[0]
                if final=="N/A" and len(indices)>2:display="You are thinking too many times without taking action."
                assert display==step["actor_feedback"] and step["repeated_official_action"]==(prev==world.last_action)
                txt+="\n"+display;prefix.append(step)
            for call in ep["base_calls"][at:]:
                assert ep["native_capacity_receipt"] and call["request"]==expected()
                if call["parsed_type"]!="native_context_exhausted":txt+="\n"+call["parsed_message"]
                at+=1
            for d in ep["refused_requests"]:assert d["request"]==expected() and d["receipt"]["input_tokens"]>=40960
            base_calls+=at+len(ep["refused_requests"])
            won=bool((prefix[-1]["environment"] if prefix else ep["initial"])["won"])
            assert won==bool(world.reward)==ep["success"] and len(prefix)<=20
            termination="environment_won" if won else "native_context_exhausted" if ep["native_capacity_receipt"] else "repeated_action" if prefix and prefix[-1]["repeated_official_action"] else "max_steps" if world.is_truncated() else "environment_done"
            assert termination==ep["termination_reason"]
            assert [(v["step"],v["command"],v["sha256"]) for v in ep["physical"] if v["kind"]=="action"]==[(s["step"],s["dispatched"],tag(s["environment"])) for s in prefix]
            assert [v["sha256"] for v in ep["physical"] if v["kind"]=="reset" and v["purpose"]=="start"]==[tag(ep["initial"])]
    error=0.
    with threadpool_limits(4):
        for i in range(0,len(forecasts),256):
            batch=forecasts[i:i+256];scores=risk.batch([r for r,_ in batch])
            error=max(error,max(abs(float(p)-expected) for p,(_,expected) in zip(scores,batch,strict=True)))
    assert error<=1e-7
    return dict(real_paths=outcome["count"],base_logical_requests=base_calls,candidate_requests=candidate_calls,retrievals=retrievals,
                recomputed_risks=len(forecasts),max_absolute_risk_error=error if forecasts else None)
