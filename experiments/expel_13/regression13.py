"""Replay historical requests and original model replies before new paths are admitted."""
from common13 import *
from online_joint import Risk13, Retriever, decide, messages, parsed, field_texts
from risk_intervention import choose
from threadpoolctl import threadpool_limits
from importlib.util import spec_from_file_location, module_from_spec

def pinned_eleven(name):
    spec=spec_from_file_location("expel13_reference_"+name,E[11].parent/(name+".py"))
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def regress(record=True):
    import tempfile
    regression,_=pinned_eleven("regression").run()
    assert regression==get(E[11]/"predictor_regression.json")
    risk=Risk13("regression")
    retriever=Retriever(risk.bank)
    packets={r["t"]:r["packet"] for r in stream(E[12]/"generation_inputs.jsonl.gz")}
    stored={r["t"]:r for r in stream(E[12]/"candidate_generation_results.jsonl.gz")}
    sources={r["t"]:r["sources"] for r in stream(E[12]/"retrieved_evidence.jsonl.gz")}
    predictions={r["t"]:r["scores"] for r in stream(E[12]/"candidate_risk_predictions.jsonl")}
    high=set(get(E[12]/"diagnostic_state_manifest.json")["groups"]["first_high"])
    historical=get(E[12]/"metrics_summary.json")["progression"]["discordant_G1_wins"]
    parse,canon=commands()
    accepted={"B":[],"C":[]}
    queries=[];score_error=0.;attempts=0
    class Replay:
        def generate(self,folder,msgs,actor,cold):
            assert actor and cold and msgs==self.old["request"]["messages"]
            put(folder/"request.json",self.old["request"])
            put(folder/"response.json",self.old["receipt"])
    replay=Replay()
    with threadpool_limits(4),tempfile.TemporaryDirectory() as tmp:
        for t,packet in packets.items():
            b=packet["state"]
            evidence=retriever.recall(b)
            assert evidence==sources[t]
            queries.append(dict(t=t,states=[s["state_id"] for s in evidence],similarity_sha256=tag([s["field_cosines"] for s in evidence]),evidence_sha256=tag(evidence)))
            for arm,oldarm in (("B","G0"),("C","G1")):
                old=stored[t]["arms"][oldarm]
                ctx=[v["evidence"] for v in evidence] if arm=="C" else []
                assert messages(packet,ctx)==old["request"]["messages"]
                parse_result=parsed(old["receipt"],packet["original_proposal"],len(b["executed_history"])+1,parse,canon)
                assert all(old[k]==v for k,v in parse_result.items())
                for name in ("O",oldarm):
                    sc=predictions[t][name]
                    score_error=max(score_error,abs(risk.predict(b,sc["dispatch"])-sc["risk"]))
                if t not in high:continue
                replay.old=old
                result=decide(arm,replay,Path(tmp)/t/arm,packet["static"],b,packet["original_proposal"],packet["current_reasoning"],risk,retriever,parse,canon)
                assert result["intervention_triggered"] and result["alternative"]["request"]==old["request"]
                attempts+=1
                if result["replacement_accepted"]:accepted[arm].append(t)
    assert len(queries)==15 and len(accepted["B"])==2 and len(accepted["C"])==6 and set(historical)<=set(accepted["C"]) and score_error<=1e-7
    pred=dict(historical_M2_regression=regression,adapter_archived_actions=45,maximum_adapter_error=score_error,parameters_sha256=PARAM_SHA)
    retrieval=dict(archived_queries=15,verified_requests=30,verified_archived_parses=30,queries=queries,all_field_cosines_exact=True,all_source_contents_exact=True)
    integration=dict(high_risk_queries=8,historical_mock_requests=attempts,accepted=accepted,three_G1_only_wins=historical,formal_games_used=0)
    return pred,retrieval,integration

def engineering():
    runtime()
    import __future__
    from native_adapter import witness,step_function,canon_function
    from branch4 import CheckedActor,World
    from online_run13 import one
    import evaluate as base
    import tempfile
    from types import SimpleNamespace
    from online_joint import decide
    wit=get(E[6]/"native_adapter_witness.json")
    assert wit==witness()
    previous_module=sys.modules.get("evaluate_agent")
    try:
        sys.modules["evaluate_agent"]=pinned_eleven("evaluate_agent")
        oldtests=pinned_eleven("protocol_tests").run()
    finally:
        if previous_module is None:sys.modules.pop("evaluate_agent",None)
        else:sys.modules["evaluate_agent"]=previous_module
    assert oldtests["count"]==17 and oldtests["formal_games_used"]==0
    # Exercise this runner against fixed replies/real static construction in all three modes.
    import online_run13 as runner
    original_generate=base.generate
    oldwork=runner.WORK
    g=get(E[11]/"new_game_manifest.json")["games"][1]
    archived=unz(E[11]/"episodes/A"/(g["task_id"]+".json.gz"))
    rule=get(E[1]/"final_rules_p1.json")
    with tempfile.TemporaryDirectory() as tmp:
        runner.WORK=Path(tmp)
        fake=SimpleNamespace()
        sent=[]
        def transport(folder,msgs,actor,cold):
            cq=len(msgs)==2
            body=dict(archived["base_calls"][0]["request"],messages=msgs,cache_prompt=not cold)
            p=folder/"response.json"
            if p.exists():assert get(folder/"request.json")==body;return get(p)
            text="> look" if cq else "> think: historical test"
            rep=dict(request_sha256=tag(body),response=dict(choices=[dict(message=dict(content=text),finish_reason="stop")],usage=dict(prompt_tokens=1,completion_tokens=1,total_tokens=2)),seconds=0)
            put(folder/"request.json",body);put(p,rep)
            sent.append(cq)
            return rep
        class FakeWorld:
            def reset(self,_):return archived["initial"]
            def call(self,op,command):return dict(archived["initial"],observation="Historical engineering fixture.",done=True,won=False)
        class FakeRisk:
            version="engineering"
            def ensure(self,_):pass
            def predict(self,b,a):return 0.90 if a=="N/A" else 0.05
        class FakeIndex:
            def recall(self,b):return [dict(evidence={"source_state":b,"observed_choices":[]})]
        try:
            base.generate=fake.generate=transport
            eps={arm:one(FakeWorld(),g,arm,{"runtime_hash":"fixture"},fake,FakeRisk(),FakeIndex(),step_function(wit),canon_function(wit)) for arm in ARMS}
            a,b,c=(eps[x] for x in ARMS)
            assert all(e["base_calls"]==a["base_calls"] for e in eps.values()) and not a["decisions"]
            assert a["trajectory"][0]["dispatched"]=="N/A"
            d,e=b["decisions"][0],c["decisions"][0]
            assert d["replacement_accepted"] and e["replacement_accepted"] and d["final_dispatched_action"]==e["final_dispatched_action"]=="look"
            assert d["original_staged_history_sha256"]==e["original_staged_history_sha256"]
            assert not d["alternative"]["sources"] and e["alternative"]["sources"]
            assert sent.count(True)==2 and sent.count(False)==3
            class Broken:
                def recall(self,b):raise RuntimeError("fixture")
            bstate=d["visible_state_before"]
            fault=decide("C",fake,Path(tmp)/"unused",archived["first_base_prompt"],bstate,"N/A",[],FakeRisk(),Broken(),commands()[0],canon_function(wit))
            assert fault["decision_reason"]=="retrieval_technical_error" and fault["final_dispatched_action"]=="N/A" and sent.count(True)==2
        finally:
            base.generate=original_generate
            runner.WORK=oldwork
    return dict(native_historical_tests=oldtests["count"],native_witness_sha256=fh(E[6]/"native_adapter_witness.json"),verified=["N/A and true staged replacement","A/B/C exact base request and response","B/C historical evidence field and single call","retrieval error retains original without candidate retry","unchanged and repeated dispatch boundaries from pinned historical tests"],live_engineering_model_calls=0,live_engineering_environment_actions=0)

if __name__=="__main__":
    p,r,i=regress()
    i["native"]=engineering()
    for name,value in [("predictor_regression",p),("retrieval_regression",r),("integration_protocol_tests",i)]:
        locked(OUT/(name+".json"),value)
    print("Verified historic risk, retrieval, candidates, 2/6 replacements and native replay")
