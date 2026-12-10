"""Archive actual reset-only screening receipts and transparent physical accounting."""
from common10 import *
def main():
    m=get(OUT/"new_game_manifest.json");by={q["game_id"]:q for q in m["discovery_events"]};assert len(by)==len(m["discovery_events"])
    receipt={}
    for k,ev in by.items():
        reply=get(WORK/"cohort_resets"/(k+".json"));assert reply["game_id"]==k and tag(reply)==ev["sha256"];receipt[k]=reply
    gzrows(OUT/"discovery_resets.jsonl.gz",(dict(game_id=g,sha256=by[g]["sha256"],reset=receipt[g]) for g in sorted(by)))
    logs=sorted(WORK.glob("*identities*.log"),key=lambda p:p.stat().st_ctime)
    broken=[p for p in logs if "pipe is being closed" in p.read_text(encoding="utf8",errors="replace").lower()]
    # The first reset-only host was restarted. It could have had one outstanding
    # request per pipe. An unreceipted reply is never used as an observed reset.
    note=dict(receipted_resets=len(receipt),unreceipted_reset_upper_bound=len(broken),Qwen_calls=0,actions=0,
        transport_evidence=[dict(sha256=fh(p),last_line=p.read_text(encoding="utf8",errors="replace").splitlines()[-1]) for p in broken],
        scope="Identity screening only. Reused persisted identical reset receipts after restart. No actor, no branch, at most one in-flight reset per interrupted serial worker.")
    put(OUT/"discovery_accounting.json",note)
    from collections import Counter
    selected=m["games"];oldrooms=get(OUT/"controlled_state_manifest.json")
    print("New games",m["counts_by_source"],"distinct openings",len(m["new_opening_multiplicities"]),"resets",len(receipt),"screen",Counter(z["status"] for z in m["screened"]),flush=True)
if __name__=="__main__":main()

