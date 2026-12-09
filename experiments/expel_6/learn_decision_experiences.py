"""One genuine model call per registered U/V contrast, with program-bound factual evidence."""
from common6 import *
SCHEMA={"decision_problem","observable_conditions","decision_lesson","applicability_limits","uncertainties","evidence_refs"}
def allowed(c):return [c["contrast_id"]+s for s in ("/prefix","/success","/failure")]
def side(branch):
    return {k:branch[k] for k in ("first_different_action","immediate_visible_feedback","immediate_environment_observation","terminal_outcome","terminal_reason")}
def facts(c):return dict(contrast_id=c["contrast_id"],source_game=c["source_game_id"],decision_step=c["decision_step"],task=c["task_description"],latest_shared_observation=c["decision_visible_state"],
    alternatives=[dict(evidence_ref=r,**side(c[k])) for r,k in zip(allowed(c)[1:],("branch_success","branch_failure"))])
def learning_request(c):
    ids=allowed(c);branches={}
    for k,ref in zip(("branch_success","branch_failure"),ids[1:]):
        z=c[k];branches[ref]={**side(z),"subsequent_actions_and_feedback":z["subsequent_actions_and_feedback"]}
    material=dict(allowed_evidence_refs=ids,task=c["task_description"],initial_visible_observation=c["initial_visible_observation"],
        decision_step=c["decision_step"],shared_visible_history=c["shared_execution_history"],latest_visible_observation=c["decision_visible_state"],branches=branches)
    return req([dict(role="user",content=prompt("learn_prompt.txt")+"\n\n"+json.dumps(material,ensure_ascii=False,indent=2))])
def resolve(c,call):
    v=None if call["fault"] else json_obj(call["model_output"]);why=call["fault"]
    if not why:
        if v is None:why="invalid_json"
        elif set(v)!=SCHEMA or any(not isinstance(v[k],str) or not v[k].strip() for k in ("decision_problem","decision_lesson")) or any(not isinstance(v[k],list) or any(not isinstance(s,str) or not s.strip() for s in v[k]) for k in SCHEMA-{"decision_problem","decision_lesson"}):why="invalid_schema"
        elif not v["evidence_refs"] or not set(v["evidence_refs"])<=set(allowed(c)):why="invalid_reference"
    return dict(experience_id="DE-"+c["contrast_id"].removeprefix("CT-"),contrast_id=c["contrast_id"],status=why or "abstracted",inference=None if why else v,
        observed_facts=facts(c),evidence_refs=allowed(c),contrast_sha256=tag(c))
def harvest():
    rows={c["contrast_id"]:c for c in jl(OUT/"decision_contrast_catalog.jsonl")};sel=get(OUT/"learning_manifest.json")["selected"]
    registered=get(OUT/"learning_freeze.json");assert registered["data"]["learning_manifest.json"]==fh(OUT/"learning_manifest.json") and all(fh(HERE/k)==h for k,h in registered["code"].items())
    model=runtime();tr=[];bank=[]
    with model.serving():
        assert fh(OUT/"model_runtime.json")==registered["runtime"] or get(OUT/"model_runtime.json")==registered["runtime_config"]
        for i,k in enumerate(sel,1):
            c=rows[k];assert c["source_target"][0] in ("U","V")
            call=structured_call(model,WORK/"learning"/k,learning_request(c));e=resolve(c,call)
            tr.append(dict(contrast_id=k,experience_id=e["experience_id"],**call,status=e["status"]));bank.append(e)
            print("learn",i,"/",len(sel),k,e["status"],flush=True)
    locked_lines(OUT/"decision_learning_trace.jsonl",tr);locked_lines(OUT/"decision_experience_bank.jsonl",bank)
    locked(OUT/"bank_freeze.json",dict(catalog=fh(OUT/"decision_contrast_catalog.jsonl"),manifest=fh(OUT/"learning_manifest.json"),trace=fh(OUT/"decision_learning_trace.jsonl"),
        bank=fh(OUT/"decision_experience_bank.jsonl"),learning_design=fh(OUT/"learning_freeze.json"),runtime=fh(OUT/"model_runtime.json"),prompt=fh(HERE/"learn_prompt.txt")))
if __name__=="__main__":harvest()
