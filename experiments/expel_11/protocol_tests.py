"""Engineering fixtures only: historical N001, native code, mock transport, no formal game."""
import tempfile
from common11 import *
from risk_intervention import choose
from actor_adapter import stage
def run():
    results={}
    def test(label,fn):fn();results[label]="passed"
    def example(a,b,*,alt="alternative",valid=True):
        calls=[];sc=[]
        def score(_,s):sc.append(s);return a if s=="original" else b
        def gen():calls.append(1);return dict(usable=valid,dispatch=alt,reason="candidate_parse_failure",parsed=alt)
        return choose({},"original",score,gen),len(calls),sc
    def check_case(a,b,cnt,replace,reason,**kw):
        r,n,sc=example(a,b,**kw);assert (n,r["replacement_accepted"],r["decision_reason"])==(cnt,replace,reason)
    cases=[("low risk no candidate",.4999,0.,0,False,"below_trigger",{}),("trigger and exact minimum reduction",.5,.3,1,True,"replace",{}),("high risk one alternative",.8,.1,1,True,"replace",{}),("insufficient reduction",.55,.4,1,False,"insufficient_reduction",{}),("alternative at exclusive ceiling",.9,.5,1,False,"alternative_risk_too_high",{}),("invalid alternative",.8,0.,1,False,"candidate_parse_failure",{"valid":False,"alt":None}),("same dispatched action",.9,.1,1,False,"same_dispatched_command",{"alt":"original"}),("nonfinite original",float("nan"),.2,0,False,"original_risk_error",{}),("nonfinite alternative",.8,float("inf"),1,False,"alternative_risk_error",{})]
    for name,a,b,n,r,k,kw in cases:test(name,lambda:check_case(a,b,n,r,k,**kw))
    def faults():
        def err(*args):raise RuntimeError("fixture")
        assert choose({},"x",err,err)["decision_reason"]=="original_risk_error"
        assert choose({},"x",lambda *_:.8,err)["decision_reason"]=="candidate_technical_error"
    test("recoverable technical faults preserve original",faults)
    model=runtime()
    import upstream as off,evaluate,evaluate_agent as runner
    from branch4 import CheckedActor,World,request,NativeLimit
    from native_adapter import witness,canon_function,step_function
    from alternative import generate
    from engineering.temporal import input_only
    wit=witness();assert wit==get(E[6]/"native_adapter_witness.json");canon=canon_function(wit);stepfn=step_function(wit)
    source=E[4]/"formal_episodes/N001/static.json.gz";ep=unz(source)["episode"]
    g=next(g for g in get(E[4]/"independent_test_manifest.json")["games"] if g["task_id"]=="N001");rules=get(E[1]/"final_rules_p1.json")["rules"]
    g=dict(g,opening_sha256=th(g["official_task"].rpartition("\n\n")[0]))
    def nofuture():
        q=next(stream(E[7]/"inputs/N.jsonl.gz"));a=q["action"];b=q["before"]
        for k in ("after","won","admissible"):
            try:input_only(dict(b,**{k:"fixture"}),a)
            except AssertionError:continue
            raise AssertionError("future accepted")
    test("future feedback, win and hidden fields rejected",nofuture)
    class Echo:
        def __init__(self):self.commands=[]
        def call(self,op,command):self.commands.append(command);return dict(ep["initial"],observation="Nothing happens.",won=False,done=False)
    def stepcase(outputs,action=None,prev=None,last_step=1,hook=True):
        w=Echo();requests=[]
        class Act(CheckedActor):
            def prompt_agent(self):
                requests.append(request(self));self.prompt_history=self.collapse_prompts(self.prompt_history)
                s=outputs[len(self.calls)];self.calls.append(dict(text=s));return s
            def review_before_dispatch(self,proposal,kind):
                d=canon(proposal)[1];ch=dict(replacement_accepted=action is not None,alternative={"parsed":action},final_dispatched_action=canon(action)[1] if action else d)
                return stage(self,proposal,kind,ch,canon)
        actor=Act(World(w),WORK/"no_test_calls",g,ep["initial"],"E2",rules,[])
        actor.curr_step=actor.env.curr_step=last_step;actor.env.last_action=prev
        (stepfn if hook else off.react.step)(actor)
        return dict(messages=request(actor),before=requests,cmd=w.commands,obs=actor.last_display,terminated=actor.env.terminated,truncated=actor.env.is_truncated())
    def retained():
        for out in (["> put tomato 1 on countertop 1"],["> think: first","> think: second","> think: third"]):
            a=stepcase(out,hook=False);b=stepcase(out)
            assert a==b and len(a["cmd"])==1
            if len(out)==1:assert a["cmd"]==["move tomato 1 to countertop 1"] and "> put tomato 1 on countertop 1" in b["messages"]["messages"][0]["content"]
            else:assert a["cmd"]==["N/A"] and b["obs"]=="You are thinking too many times without taking action."
    test("retained normalization alias and N/A preserve next native request byte-for-byte",retained)
    def replaced():
        for out in (["> look"],["> think: first","> think: second","> think: third"]):
            res=stepcase(out,"put tomato 1 on countertop 1");assert res["cmd"]==["move tomato 1 to countertop 1"] and res["obs"]=="Nothing happens."
            assert res["messages"]["messages"][0]["content"].endswith("> move tomato 1 to countertop 1\nNothing happens.")
            if len(out)>1:assert "> think: third\n> move" in res["messages"]["messages"][0]["content"]
    test("replacement and native fallback stage only final dispatch and actual observation",replaced)
    def stops():
        assert stepcase(["> look"],prev="look")["terminated"] and not stepcase(["> look"],"inventory",prev="look")["terminated"]
        assert stepcase(["> look"],"inventory",prev="inventory")["terminated"]
        assert stepcase(["> look"],last_step=20)["truncated"]
        from capacity import confirmed_boundary
        assert confirmed_boundary(dict(response=dict(choices=[dict(finish_reason="length")],usage=dict(prompt_tokens=40959,completion_tokens=1,total_tokens=40960)),input_tokens=40959,native_context=40960))
    test("repeat decision uses final action, native maximum and context rules",stops)
    class Archived:
        def __init__(self):self.i=0
        def reset(self,g):return ep["initial"]
        def call(self,op,command):
            r=ep["trajectory"][self.i];self.i+=1;assert command==r["dispatched"];return r["environment"]
    class Low:version="engineering-fixture"
    Low.predict=lambda self,*_:0.
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        old=runner.WORK;runner.WORK=Path(tmp);orig=evaluate.generate
        index={tag(c["request"]):c for c in ep["model_calls"]};sent=[]
        def archived(folder,msgs,actor,cold):
            rq=dict(ep["model_calls"][0]["request"],messages=msgs,cache_prompt=not cold)
            q=tag(rq);c=index[q];assert rq==c["request"]
            if (folder/"response.json").exists():return get(folder/"response.json")
            r=dict(request_sha256=q,response=c["response"],seconds=0.);put(folder/"request.json",rq);put(folder/"response.json",r);sent.append(q);return r
        try:
            evaluate.generate=archived
            def trace():
                mockfreeze=dict(runtime_hash="fixture")
                a=runner.one(Archived(),g,"A",mockfreeze,model,None,stepfn,canon);b=runner.one(Archived(),g,"B",mockfreeze,model,Low(),stepfn,canon)
                rr=lambda z:[(c["request"],c["response"]) for c in z]
                assert rr(a["base_calls"])==rr(b["base_calls"])==rr(ep["model_calls"]) and len(sent)==len(a["base_calls"])
                assert all(c["shared"] for c in b["transport"]) and a["success"]==b["success"]==ep["success"]
                for s,t in zip(a["trajectory"],b["trajectory"],strict=True):assert all(s[k]==t[k] for k in ("dispatched","environment","actor_feedback"))
                assert all(not d["intervention_triggered"] and d["original_staged_history_sha256"]==d["final_staged_history_sha256"] for d in b["decisions"])
            test("end-to-end retained real historical episode, exact requests and deterministic transport reuse",trace)
            def candidate():
                class Source:
                    def __init__(self,reply):self.reply=reply;self.calls=0
                    def generate(self,p,msgs,actor,cold):
                        self.calls+=1;rq=dict(ep["model_calls"][0]["request"],messages=msgs,cache_prompt=False);put(p/"request.json",rq)
                        put(p/"response.json",dict(request_sha256=tag(rq),response=dict(choices=[dict(message={"content":self.reply})])))
                act=CheckedActor(World(Echo()),WORK/"no_test_calls",g,ep["initial"],"E2",rules,[])
                from continuation_policy import visible
                b=visible(ep["initial"],[]);initial=request(act);static=initial["messages"][0]["content"]
                for i,(text,expected) in enumerate([("think: unknown","candidate_parse_failure"),("> put tomato 1 in countertop 1","same_dispatched_command"),("> look","valid_distinct")]):
                    src=Source(text);r=generate(src,Path(tmp)/str(i),static,b,"put tomato 1 on countertop 1",[],act.llm_parser,canon,1)
                    assert (src.calls,r["reason"],request(act))==(1,expected,initial) and r["request"]["max_tokens"]==-1
            test("detached one-shot candidate native parsing, spelling and unchanged static actor",candidate)
            def real_hook():
                from types import SimpleNamespace
                tgame=dict(g,task_id="mock-fork")
                def transport(folder,msgs,actor,cold):
                    is_alt="candidate" in folder.parts
                    text="> put tomato 1 on countertop 1" if is_alt else "> think: mock thought"
                    rq=dict(ep["model_calls"][0]["request"],messages=msgs,cache_prompt=not cold)
                    res=dict(request_sha256=tag(rq),response=dict(choices=[dict(message=dict(content=text),finish_reason="stop")],usage=dict(prompt_tokens=1,completion_tokens=1,total_tokens=2)),seconds=0.)
                    put(folder/"request.json",rq);put(folder/"response.json",res);return res
                class W:
                    def reset(self,_):return ep["initial"]
                    def call(self,op,command):
                        d=get(Path(tmp)/"formal/B/mock-fork/ready-01.json");assert d["original_action"]=="N/A" and d["replacement_accepted"] and d["final_dispatched_action"]==command=="move tomato 1 to countertop 1"
                        return dict(ep["initial"],observation="Recorded engineering reply.",won=False,done=True)
                evaluate.generate=transport
                r=runner.one(W(),tgame,"B",dict(runtime_hash="fixture"),SimpleNamespace(generate=transport),SimpleNamespace(version="fixture",predict=lambda b,a:.95 if a=="N/A" else .1),stepfn,canon)
                assert len(r["base_calls"])==3 and len(r["decisions"])==len(r["trajectory"])==1
                assert r["trajectory"][0]["actor_feedback"]=="Recorded engineering reply." and all(c["parsed_type"]=="thought" for c in r["base_calls"])
            test("end-to-end accepted N/A replacement sealed before environment, authentic base thoughts",real_hook)
        finally:runner.WORK=old;evaluate.generate=orig
    return dict(checks=results,count=len(results),historical_fixture=rel(source),source_sha256=fh(source),actual_Qwen_calls=0,actual_environment_actions=0,formal_games_used=0)
if __name__=="__main__":
    d=run();locked(OUT/"intervention_protocol_tests.json",d);print(d["count"],"protocol tests passed.")
