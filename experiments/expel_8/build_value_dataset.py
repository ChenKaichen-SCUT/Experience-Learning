"""Data custodian. Reconstruct distinct executed suffixes from the sealed episode paths."""
from collections import Counter, defaultdict
from itertools import combinations
import time
from common8 import *

def event(r):
    return dict(actual_dispatched_action=r["action"]["dispatched_command"],
                visible_observation=r["after"]["visible_observation"],
                raw_environment_observation=r["after"]["raw_environment_observation"],
                receipt_sha256=r["provenance"]["receipt_sha256"])

def population(rows):
    states=defaultdict(list)
    for r in rows:
        states[r["decision_state_id"]].append(r)
    kinds=Counter(); differing=set(); multi=set()
    for k, cs in states.items():
        if len(cs)>1: multi.add(k)
        for a,b in combinations(cs,2):
            sa,fa,sb,fb=(a["observed_success_count"],a["observed_failure_count"],
                         b["observed_success_count"],b["observed_failure_count"])
            if sa*(sb+fb)!=sb*(sa+fa): differing.add(k); kinds["unequal_fraction"]+=1
            else: kinds["equal_fraction"]+=1
            kinds["both_always_success" if not (fa or fb) else "both_always_failure" if not (sa or sb)
                  else "at_least_one_mixed" if (sa and fa) or (sb and fb) else "pure_opposite"]+=1
    n=[len(r["distinct_continuations"]) for r in rows]
    return dict(conditions=len(rows),games=len({r["game_id"] for r in rows}),states=len(states),
                multi_action_states=len(multi),states_with_unequal_fraction=len(differing),
                candidate_pairs=sum(len(v)*(len(v)-1)//2 for v in states.values()),pair_types=dict(kinds),
                condition_continuations=sum(n),multiple_tail_conditions=sum(c>1 for c in n),
                singleton_conditions=n.count(1),max_tails_per_condition=max(n),
                mixed_conditions=sum(bool(r["observed_success_count"] and r["observed_failure_count"]) for r in rows),
                mixed_not_half=sum(bool(r["observed_success_count"] and r["observed_failure_count"] and
                                        r["observed_success_count"]!=r["observed_failure_count"]) for r in rows),
                continuation_count_histogram=dict(sorted(Counter(n).items())))

def build():
    tic=time.perf_counter()
    names=["transition_dataset.jsonl.gz","source_episode_index.jsonl.gz","game_identities.json"]
    cp=get(OUT/"checkpoint_manifest.json")["referenced_files"]
    validate(OLDOUT,{k:cp[k] for k in names})
    trans={r["transition_id"]:r for r in lines(OLDOUT/names[0])}
    episodes=lines(OLDOUT/names[1]); games=get(OLDOUT/names[2])
    events={k:event(r) for k,r in trans.items()}; evkeys={k:tag(v) for k,v in events.items()}
    proofs={k:set(map(tuple,r["provenance"]["episode_prefix"])) for k,r in trans.items()}
    seen=defaultdict(set); groups={}; paths={}; epids=set(); aliases=0; logical_steps=0
    for k,r in trans.items():
        pr=r["provenance"]; st=tag([r["game_id"],pr["reset_sha256"],r["before"]])
        assert st==r["state_id"] and tag([st,r["action"]])==r["input_id"]
        assert tag([r["input_id"],r["after"],pr["receipt_sha256"]])==k
    for e in episodes:
        h,g,ids=e["episode_hash"],e["game_id"],e["transitions"]
        assert h not in epids; epids.add(h)
        reset=games[g]["reset_sha256"]; prefix=tag([g,reset])
        assert type(e["success"]) is bool and len(ids)==e["steps"]
        assert tag([g,reset,ids,e["success"]])==e["receipt_path_sha256"]
        if ids: assert trans[ids[-1]]["after"]["won"]==e["success"]
        token=[evkeys[k] for k in ids]; pid=tag([g,reset,token])
        p=paths.setdefault(pid,dict(path_id=pid,game_id=g,t=e["t"],reset_sha256=reset,
            actual_actions_and_feedback=[events[k] for k in ids],transition_ids=ids,terminal_outcome=e["success"],
            source_receipt_refs=[]))
        assert p["transition_ids"]==ids and p["terminal_outcome"]==e["success"]
        p["source_receipt_refs"].append(dict(episode_hash=h,termination_reason=e["termination"],
            locators=[s["locator"] for s in e["sources"]]))
        aliases+=sum(len(s["aliases"]) for s in e["sources"]); logical_steps+=len(ids)
        for j,k in enumerate(ids):
            r=trans[k]; ev=events[k]; cmd=ev["actual_dispatched_action"]; receipt=ev["receipt_sha256"]
            assert (r["game_id"],r["decision_step"],r["provenance"]["reset_sha256"])==(g,j+1,reset)
            assert (h,prefix) in proofs[k]; seen[k].add((h,prefix))
            ds=tag([g,reset,r["state_id"],prefix]); cid=tag([ds,cmd]); tail=tag(token[j+1:])
            row=groups.setdefault(cid,dict(condition_id=cid,decision_state_id=ds,game_id=g,t=e["t"],
                decision_step=j+1,reset_sha256=reset,verified_prefix_sha256=prefix,visible_state_id=r["state_id"],
                visible_state=r["before"],actual_dispatched_action=cmd,input_id=r["input_id"],transition_id=k,
                observed_immediate_effect={**ev,"explicit_no_effect":r["y_no_effect"]},tails={}))
            assert row["transition_id"]==k
            c=row["tails"].setdefault(tail,dict(continuation_id=tail,observed_path_id=pid,
                actual_subsequent_actions_and_feedback=[events[x] for x in ids[j+1:]],terminal_outcome=e["success"],
                reasons=set(),source_episode_hashes=[]))
            assert c["terminal_outcome"]==e["success"] and c["observed_path_id"]==pid
            c["reasons"].add(e["termination"]); c["source_episode_hashes"].append(h)
            prefix=tag([prefix,cmd,ev["visible_observation"],receipt])
    assert seen==proofs
    rows=sorted(groups.values(),key=lambda r:(r["t"],r["decision_step"],r["condition_id"]))
    suffixes=set()
    for r in rows:
        tails=r.pop("tails"); ordered=[tails[k] for k in sorted(tails)]; suffixes.update(tails)
        for c in ordered:
            c["termination_reasons"]=sorted(c.pop("reasons")); c["source_episode_hashes"].sort()
        wins=sum(c["terminal_outcome"] for c in ordered); n=len(ordered)
        r.update(distinct_continuations=ordered,observed_success_count=wins,observed_failure_count=n-wins,
            observed_success_fraction=wins/n,
            source_receipt_refs=sorted(h for c in ordered for h in c["source_episode_hashes"]))
        # E7 category membership is only an integrity check, never a count.
        assert set(trans[r["transition_id"]]["terminal"]["outcomes"]) >= {c["terminal_outcome"] for c in ordered}
    vals=population(rows)
    vals.update(by_cohort={s:population([r for r in rows if r["t"][0]==s]) for s in "UVN"},
                source_episode_hashes=len(epids),logical_source_aliases=aliases,episode_step_memberships=logical_steps,
                distinct_whole_paths=len(paths),distinct_suffix_sequences_global=len(suffixes),
                distinct_whole_paths_by_terminal=dict(Counter(str(p["terminal_outcome"]) for p in paths.values())),
                source_conditions_by_input=len({r["input_id"] for r in rows}),
                source_transition_rows=len(trans),empty_path_count=sum(not p["transition_ids"] for p in paths.values()),
                terminal_semantics="Wins include only distinct observed tails. The same tail text may occur under different conditions. These are nested observations, not independent trials.")
    gzrows(OUT/"value_dataset.jsonl.gz",rows)
    gzrows(OUT/"continuation_paths.jsonl.gz",(paths[k] for k in sorted(paths)))
    put(OUT/"value_dataset_summary.json",vals)
    return time.perf_counter()-tic

if __name__=="__main__":
    put(OUT/"costs/data_build.json",{"seconds":build()})
