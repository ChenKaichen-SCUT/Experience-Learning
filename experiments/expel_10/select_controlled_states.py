"""Project history into selection-safe fields. Selection never receives branch labels or lengths."""
from collections import defaultdict,Counter
from functools import lru_cache
from common10 import *
def project():
    rows=csvrows(E[9]/"candidate_progress_comparison.csv")
    wins={r["game_id"]:bool(int(r["static_win"])) for r in csvrows(E[4]/"task_comparison.csv")}
    grouped=[]
    for r in rows:
        if r["split"]!="UV_N":continue
        g,s,p=[r[k] for k in ("game_id","parent","pair_id")]
        arms=[dict(command=r[c+"_action"],input_id=r[c+"_input"],risk=1-float(r[c+"_E"]),P=float(r[c+"_P"])) for c in "AB"]
        e=min(range(2),key=lambda i:arms[i]["risk"]);pr=max(range(2),key=lambda i:arms[i]["P"])
        strict=e!=pr and arms[0]["risk"]!=arms[1]["risk"] and arms[0]["P"]!=arms[1]["P"]
        grouped.append(dict(game_id=g,parent=s,pair_id=p,t=r["t"],depth=int(r["depth"]),static_win=wins[g],strict=strict,
            order=tag([42,g,s,p]),E=arms[e],P=arms[pr],status="eligible_for_replay" if strict else "no_strict_disagreement"))
    assert len(grouped)==379 and sum(q["strict"] for q in grouped)==206
    return sorted(grouped,key=lambda q:q["order"])
@lru_cache(maxsize=4)
def archived(locator):
    fn,_,n=locator.partition("#");f=ROOT/fn
    if n:q=next(x for i,x in enumerate(stream(f),1) if i==int(n))
    else:q=unz(f) if f.suffix==".gz" else get(f)
    return q.get("episode",q)
class Custodian:
    def __init__(self):
        self.nodes={r["state_id"]:r for r in stream(E[9]/"progress_graph.jsonl.gz") if r["t"].startswith("N")}
        self.index={q["episode_hash"]:q for q in stream(E[7]/"source_episode_index.jsonl.gz") if q["t"].startswith("N")}
    def source(self,node):
        h=min(node["source_episode_refs"]);loc=min(s["locator"] for s in self.index[h]["sources"]);ep=archived(loc)
        assert tag(ep)==h;return ep,dict(episode_sha256=h,locator=loc)
    def spec(self,q):
        node=self.nodes[q["parent"]];n=q["depth"];assert n==node["depth"]<20 and not node["current_receipt_done"] and not node["current_receipt_won"]
        ep,src=self.source(node)
        prefix=[{k:r[k] for k in ("step","official_action","dispatched","environment","actor_feedback","repeated_official_action")} for r in ep["trajectory"][:n]]
        arms={}
        for arm in ("E","P"):
            a=q[arm];edge=next(r for r in node["outgoing_actual_actions"] if r["action"]==a["command"] and r["input_id"]==a["input_id"])
            after=self.nodes[edge["state_after"]];ep2,ref=self.source(after);r=ep2["trajectory"][n]
            assert r["dispatched"]==a["command"]
            arms[arm]=dict(**a,official_action=r["official_action"],source=ref)
        return dict(**{k:q[k] for k in ("game_id","parent","pair_id","t","depth","static_win","order")},before=node["before_state"],
            verified_prefix_hash=node["verified_prefix_hash"],prefix=prefix,prefix_source=src,arms=arms)
def select():
    runtime()
    from world4 import worker
    from continuation_policy import restore,Mismatch
    rows=project();cust=Custodian();games={g["game_id"]:g for g in get(E[4]/"independent_test_manifest.json")["games"]}
    assert {games[q["game_id"]]["split"] for q in rows}=={"valid_train"}
    used=set();selected=[];ct=Counter();events=WORK/"preflight_events.jsonl";proofs=[]
    for s in (False,True):assert len({r["game_id"] for r in rows if r["static_win"]==s and r["strict"]})==(36 if s else 43)
    with worker("valid_train","expel10-preflight") as w:
        for q in rows:
            if not q["strict"]:continue
            s=q["static_win"];gid=q["game_id"];pair=q["pair_id"];g=games[gid]
            if gid in used:q["status"]="same_game_as_selected";continue
            if ct[s]>=8:q["status"]="technical_reserve";continue
            try:
                spec=cust.spec(q);actor,init,steps,proof=restore(w,g,spec,"pi1",WORK/"no_calls",lambda v:append(events,dict(pair_id=pair,**v)))
            except Mismatch as exc:
                q.update(status="preflight_technical_mismatch",reason=str(exc));continue
            used.add(gid);ct[s]+=1;q["status"]="selected";selected.append(spec);proofs.append(proof)
    assert len(selected)==16 and set(ct.values())=={8}
    zipped(OUT/"controlled_prefix_packets.json.gz",selected);jl(OUT/"preflight_proofs.jsonl",proofs)
    locked(OUT/"controlled_state_manifest.json",dict(seed=42,source_sha256=fh(E[9]/"candidate_progress_comparison.csv"),safe_selection_fields=["game_id","parent","pair_id","depth","dispatched_actions","E","P","historical_static_win"],pairs=len(rows),disagreements=sum(q["strict"] for q in rows),selected=[q["pair_id"] for q in selected],selection_and_reserves=rows,preflight_events=lines(events),packets_sha256=fh(OUT/"controlled_prefix_packets.json.gz")))
    print("Verified controlled states",[(s["t"],s["depth"]) for s in selected],flush=True)
if __name__=="__main__":select()

