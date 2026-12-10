"""Exercise the online cache-miss path on real archived strings, without invoking any agent or environment."""
import numpy as np
from common10 import *
def audit():
    import online_predictor as op
    from state_action_encoder import spec
    m=op.Online()
    meta={r["key"]:r for r in stream(E[7]/"embeddings/inputs/texts.jsonl.gz")}
    source=sorted((r for r in stream(E[7]/"inputs/N.jsonl.gz") if r["before"]["executed_history"]),key=lambda r:tag([42,r["input_id"]]))
    r=next(r for r in source if len(meta[th(spec(r["before"],r["action"])[0]["history"])]["chunk_sizes"])>1)
    fields=spec(r["before"],r["action"])[0];keys={th(fields[k]) for k in ("history","candidate")};original={k:m.bank.pop(k).copy() for k in keys}
    op.WORK=WORK/"native_interface_audit";ticket=op.WORK/"native_encodings.jsonl"
    output=m.candidates(r["before"],[r["action"]["dispatched_command"]])[0];event=lines(ticket)[-1]
    assert set(event["metadata"])==keys
    errors={}
    for k in keys:
        assert event["metadata"][k]["token_ids_sha256"]==meta[k]["token_ids_sha256"] and event["metadata"][k]["chunk_sizes"]==meta[k]["chunk_sizes"]
        errors[k]=float(abs(m.bank[k]-original[k]).max());assert errors[k]<2e-6
    out=dict(source_input_id=r["input_id"],source_cohort="N",real_dispatch=output["dispatched_command"],method="Evict one genuine candidate string and its genuine multi-segment history from the input cache; re-encode via the actual online miss path.",
        revision=get(E[7]/"feature_config.json")["revision"],native_event=event,max_absolute_vector_error=errors,base_Qwen=0,environment_actions=0,scope="Engineering validation only; never supplied to an agent, predictor or arbiter as training data.")
    put(OUT/"native_interface_audit.json",out);print("Native text fallback",len(keys),"vectors",max(errors.values()),"max error",flush=True)
if __name__=="__main__":audit()

