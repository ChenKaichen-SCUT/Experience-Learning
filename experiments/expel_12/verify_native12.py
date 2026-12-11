"""Portable replay of real receipts and prompts. Uses native parser and world code without a live game."""
import re,__future__
from common12 import *
from continuation_policy import visible
def replay(ep,g,st,choice,proof):
    parse,canon=commands();wit=get(E[6]/"native_adapter_witness.json");ref=get(E[11]/"native_replay_reference.json");scope={"re":re}
    exec(ref["process_observation"],scope)
    exec(compile(wit["sources"]["world"],"<archived native environment adapter>","exec",flags=__future__.annotations.compiler_flag),scope)
    class World:
        curr_step=1;last_action=None;terminated=False;truncated=False;reward=False
        def is_truncated(self):return self.curr_step>20
        def is_terminated(self):return self.terminated
        def alfworld_run(self,a):
            assert (a,canon(a)[1])==(s["official_action"],s["dispatched"])
            rr=s["environment"];return scope["process_observation"](rr["observation"]),rr["won"],rr["done"]
    w=World();cfg=ref["static"][g["task_type"]];txt=cfg["instruction_prefix"]+g["official_task"]
    cs=ep["base_calls"];ss=ep["trajectory"];at=0;ss0=[];n=st["decision_step"];init=ep["initial"];calls_at_fork=0
    assert tag(init)==g["reset_sha256"]==st["reset_sha256"] and init["game_id"]==g["game_id"] and len(ss)<=20
    def msg(s):return dict(role="user",content=s)
    def rq():return dict(cfg["request_config"],messages=[msg(txt)],cache_prompt=bool(at))
    for i,s in enumerate(ss,1):
        assert w.curr_step==s["step"]==i and not (w.terminated or w.is_truncated() or ss0 and ss0[-1]["environment"]["done"])
        ix=s["model_call_indices"];assert ix==list(range(at+1,at+len(ix)+1)) and 1<=len(ix)<=3
        if i==n:
            b=visible(init,ss0);assert tag(b)==st["visible_sha256"] and chain(g["game_id"],tag(init),ss0)==st["prefix_hash"]
            assert tag(rq())==proof["before_request_sha256"] and proof["prefix_receipts"]==[tag(u["environment"]) for u in ss0] and proof["prefix_actions"]==[u["dispatched"] for u in ss0]
            assert (proof["remaining_before"],proof["previous_official"],proof["actor_next"],proof["env_next"])==(21-n,w.last_action,n,n)
            assert proof["parent"]==st["parent"] and proof["prefix_hash"]==st["prefix_hash"] and proof["reset_sha256"]==tag(init)
        original=None
        for j,_ in enumerate(ix):
            c=cs[at];assert c["request"]==rq() and c["step"]==i
            rep=c["response"]["choices"][0];assert rep["finish_reason"]!="length"
            m,k,o=parse(rep["message"]["content"].strip().replace("\n",""),i,False)
            assert (m.content,k)==(c["parsed_message"],c["parsed_type"])
            previous=txt;txt+="\n"+m.content;at+=1
            if k=="action":original=o["action"];assert j==len(ix)-1
        if original is None:assert len(ix)==3;original="N/A"
        action=original
        if i==n:
            calls_at_fork=at
            assert proof["base_calls_through_proposal"]==at and proof["base_call_receipt_sha256"]==tag(cs[:at])
            assert [tag(c["request"]) for c in cs[:at]]==st["base_request_sha256"] and [tag(c["response"]) for c in cs[:at]]==st["base_response_sha256"]
            wire=[msg(previous),msg(m.content)];assert tag(wire)==proof["staged_before_sha256"]==st["staged_before_dispatch_sha256"]
            action=choice["final_proposal"]
            if choice["valid_distinct"]:
                assert canon(action)[1]!=canon(original)[1];new=msg("> "+canon(action)[1])
                if k=="action":wire[-1]=new;txt=previous+"\n"+new["content"]
                else:wire.append(new);txt+="\n"+new["content"]
            else:assert action==original
            assert tag(wire)==proof["staged_after_sha256"] and canon(action)==(proof["final_official"],proof["final_dispatch"])
        prev=w.last_action;display=scope["step"](w,action)[0]
        if action=="N/A" and len(ix)>2:display="You are thinking too many times without taking action."
        assert display==s["actor_feedback"] and (prev==w.last_action)==s["repeated_official_action"];txt+="\n"+display;ss0.append(s)
        if i==n:assert tag(rq())==proof["request_after_fork_sha256"]
    for c in cs[at:]:
        assert ep["native_capacity_receipt"] and c["request"]==rq()
        if c["parsed_type"]!="native_context_exhausted":assert c["parsed_type"]=="thought";txt+="\n"+c["parsed_message"]
        at+=1
    for denied in ep["refused_requests"]:assert denied["request"]==rq() and denied["receipt"]["input_tokens"]>=40960
    won=ss[-1]["environment"]["won"];assert won==ep["success"]==bool(w.reward)
    why="environment_won" if won else "native_context_exhausted" if ep["native_capacity_receipt"] else "repeated_action" if ss[-1]["repeated_official_action"] else "max_steps" if w.is_truncated() else "environment_done"
    assert ep["termination_reason"]==why
    assert [(v["step"],v["command"],v["sha256"]) for v in ep["physical"] if v["kind"]=="action"]==[(v["step"],v["dispatched"],tag(v["environment"])) for v in ss]
    assert [(v["purpose"],v["sha256"]) for v in ep["physical"] if v["kind"]=="reset" and v["purpose"]=="start"]==[("start",tag(init))]
    return len(cs),calls_at_fork
