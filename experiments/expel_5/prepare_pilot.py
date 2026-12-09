"""Select using identities, complete receipts and verified prefixes only; export pre-dispatch input."""
import gzip
import json
from common5 import *
from verify_evidence import proof4

def make_manifest():
    vs=views();states=get(E4/"test_decision_states.json")["states"]
    plan=get(E4/"formal_execution_plan.json")["roster"]
    ps={x["t"]:x for x in jl(E4/"dynamic_selection_predictions.jsonl")}
    proofs={(x["t"],x["condition"]):{k:v for k,v in x.items() if k not in ("t","condition")} for x in jl(E4/"formal_prefix_verification.jsonl")}
    ix={(x["t"],x["condition"]):{k:x[k] for k in ("file","episode_sha256","kind")} for x in jl(E4/"dynamic_evaluation_episodes.jsonl")}
    rows=[];audit=[]
    for t,v in sorted(vs.items()):
        st=states[t];j=plan[t];h=ps[t]["methods"]["D-Local5"]["F"][0]
        ak,bk=(j["aliases"][a] for a in ("B1","D4F"));A,B=ix[t,ak],ix[t,bk]
        ok_a=(E4/A["file"]).is_file(); ok_b=(E4/B["file"]).is_file() and B["kind"]=="history_suffix"
        matched=False
        if st["reached"] and h and v["candidates"] and ok_a and ok_b:
            pre_row,st2,core=pre(t);assert st==st2 and j["actions"]["D4F"][0]==h
            for k,chosen in ((ak,None),(bk,h)):
                proof4(proofs[t,k],core,v["static"],chosen)
                assert proofs[t,k]["branch_request_sha256"]==j["jobs"][k]["request_sha256"]
            assert A["kind"]=="static_suffix" and h in st["candidate_contents"]
            assert tag(replaced(core["next_static_request"],catalog()[v["static"][0]],catalog()[h]))==j["jobs"][bk]["request_sha256"]
            matched=True
            rows.append(dict(t=t,game_id=v["game_id"],order_hash=tag([42,v["game_id"]]),source=h,source_sha256=src(h)["body_sha256"],
                prefix_sha256=st["prefix_sha256"],static_ids=v["static"],A=A,B=B,A_request=j["jobs"][ak]["request_sha256"],B_request=j["jobs"][bk]["request_sha256"]))
        audit.append(dict(t=t,game_id=v["game_id"],reached=st["reached"],original_candidates=len(v["candidates"]),static_receipt=ok_a,historical_receipt=ok_b,common_prefix=matched))
    rows.sort(key=lambda s:(s["order_hash"],s["game_id"]))
    assert len(audit)==128 and len(rows)>=48 and len(set(x["game_id"] for x in rows))==len(rows)
    return dict(start=START,seed=42,order="SHA256(canonical JSON [42,game_id]) ascending",all_games=audit,eligible=len(rows),selected=rows[:48],reserve=rows[48:])

def model_stream(path):
    # The gzip object is canonical, compact, sorted JSON. Find the episode's model-call array,
    # decode one object at a time, never decoding the trajectory, terminal label or subsequent calls.
    needle='"model_calls":['
    with gzip.open(path,"rt",encoding="utf8",newline="") as f:
        b=""
        while needle not in b:
            chunk=f.read(4096);assert chunk,"Missing archived model calls"
            b=b[-len(needle):]+chunk
        b=b.split(needle,1)[1];decoder=json.JSONDecoder()
        while True:
            while not b:
                b=f.read(4096);assert b
            if b.startswith("]"):return
            if b.startswith(","):b=b[1:]
            while True:
                try: v,n=decoder.raw_decode(b);break
                except json.JSONDecodeError:
                    more=f.read(4096);assert more,"Incomplete archived model call";b+=more
            yield v
            b=b[n:]

def proposed(path,prefix):
    stream=model_stream(path)
    try:
        for old in prefix["model_calls"]:assert next(stream)==old
        part=[]
        for c in stream:
            assert c["step"]==4
            if not part:assert c["request"]==prefix["next_static_request"]
            else:
                last=part[-1];msg=last["request"]["messages"][0]["content"]+"\n"+last["parsed_message"]
                assert c["request"]==dict(last["request"],messages=[dict(role="user",content=msg)])
            part.append(c)
            if c["parsed_type"]!="thought" or len(part)==3:break
        return part
    finally:stream.close()

def prepare_row(row):
    t=row["t"];prefix,st,core=pre(t); assert core["next_static_request"] is not None
    body=src(row["source"]);pc=proposed(E4/row["A"]["file"],prefix)
    # No new tool/environment response enters the proposal. The parser and its native thought limit are unchanged.
    prop=[dict(type=c["parsed_type"],text=c["parsed_message"]) for c in pc if c["parsed_type"] in ("thought","action")]
    initial,sep,target=st["initial_context"].rpartition("\n\n")
    assert sep and st["initial_visible_observation"].endswith(st["initial_context"])
    history=[]
    for s in prefix["trajectory"]:
        calls=[prefix["model_calls"][i-1] for i in s["model_call_indices"]]
        history.append(dict(step=s["step"],thoughts=[c["parsed_message"] for c in calls if c["parsed_type"]=="thought"],
            action=s["official_action"],dispatched=s["dispatched"],observation=s["actor_feedback"]))
    ctx=dict(current_task=target,initial_observation=initial,execution_history=history,latest_observation=history[-1]["observation"],
             remaining_steps=st["remaining_steps"],proposed_decision=prop)
    source=dict(opening=body["opening"],indexed_records=[dict(step=s["step"],record=s["original_text"],**({"original_thought":s["thought"]} if s["thought"] else {})) for s in body["steps"]])
    instruction=(HERE/"extractor_prompt.txt").read_text(encoding="utf8").strip()
    msg=instruction+"\n\n"+json.dumps(dict(current=ctx,historical_source=source),ensure_ascii=False,indent=2)
    req=dict(model=get(E4/"model_runtime.json")["model"],messages=[dict(role="user",content=msg)],stream=False,temperature=0,top_k=1,top_p=1,min_p=0,repeat_penalty=1,seed=42,
             cache_prompt=False,max_tokens=-1,chat_template_kwargs={"enable_thinking":False})
    return dict(t=t,source=row["source"],source_sha256=body["body_sha256"],prefix_sha256=row["prefix_sha256"],current=ctx,proposal_cost=costs(pc),
        proposal_call_hashes=[tag(c) for c in pc],proposal_seconds=sum(c["seconds"] for c in pc),actual_proposal_action=any(c["type"]=="action" for c in prop),
        request=req,request_sha256=tag(req))
def run(batch):
    if batch=="pilot":lock(OUT/"pilot_manifest.json",make_manifest())
    else:
        g=get(OUT/"metrics_summary.json");assert g["advance"] is True
    locked_lines(batch_dir(batch)/"extraction_requests.jsonl",[prepare_row(r) for r in manifest(batch)])
if __name__=="__main__":run(sys.argv[1] if len(sys.argv)>1 else "pilot")
