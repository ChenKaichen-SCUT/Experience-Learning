"""Derive one observation per exact game, reset, complete receipt prefix and dispatch."""
from collections import Counter,defaultdict
from common12 import *
from engineering.temporal import input_only,feedback_label
def build():
    plan=get(E[7]/"split_manifest.json")["plans"]["UV_N"]
    learn=set(plan["train_games"]);ids=get(E[7]/"game_identities.json")
    assert len(learn)==157
    train={r["transition_id"]:r for r in stream(E[7]/"training/UV_N.jsonl.gz")}
    rows={r["transition_id"]:r for r in stream(E[7]/"transition_dataset.jsonl.gz") if r["game_id"] in learn}
    assert set(rows)==set(train) and len(rows)==10036
    games=get(E[11]/"new_game_manifest.json")["games"]
    banned={g["game_id"] for g in games};openings={g["opening_sha256"] for g in games}
    test=set(plan["test_games"])
    assert not (learn & (banned|test)) and not {ids[g]["initial_text_sha256"] for g in learn}&(openings|{ids[g]["initial_text_sha256"] for g in test})
    refs=defaultdict(list);episodes={}
    for ep in stream(E[7]/"source_episode_index.jsonl.gz"):
        g=ep["game_id"]
        if g not in learn:continue
        rh=ids[g]["reset_sha256"];h=tag([g,rh]);eid=ep["episode_hash"];assert eid not in episodes
        episodes[eid]=sorted({a["locator"] for a in ep["sources"]});ts=ep["transitions"]
        assert len(ts)==ep["steps"] and tag([g,rh,ts,ep["success"]])==ep["receipt_path_sha256"]
        if ts:assert rows[ts[-1]]["after"]["won"]==ep["success"]
        for i,k in enumerate(ts,1):
            r=rows[k];p=r["provenance"];assert (g,rh,i)==(r["game_id"],p["reset_sha256"],r["decision_step"])
            refs[k].append((eid,h,ep["success"]));h=tag([h,r["action"]["dispatched_command"],r["after"]["visible_observation"],p["receipt_sha256"]])
    groups={};examples={}
    for k,r in rows.items():
        g=r["game_id"];pr=r["provenance"];b=r["before"];a=r["action"];rh=pr["reset_sha256"];obs=r["after"];inp=r["input_id"]
        input_only(b,a);assert tag([g,rh,b])==r["state_id"] and tag([r["state_id"],a])==inp and tag([inp,obs,pr["receipt_sha256"]])==k
        assert train[k]["game_id"]==g and train[k]["input_id"]==inp and train[k]["y"]==feedback_label(obs)==r["y_no_effect"]
        assert sorted((eh,h) for eh,h,_ in refs[k])==sorted(map(tuple,pr["episode_prefix"]))
        byprefix=defaultdict(list)
        for eh,h,win in refs[k]:byprefix[h].append((eh,win))
        for h,ref in byprefix.items():
            sid=tag([g,rh,r["state_id"],h]);cmd=a["dispatched_command"];eid=tag([sid,cmd]);assert eid not in examples
            outcomes=sorted({w for _,w in ref});gs=groups.setdefault(sid,set());assert cmd not in gs;gs.add(cmd)
            examples[eid]=dict(experience_id=eid,decision_state_id=sid,source_game_id=g,reset_sha256=rh,verified_prefix_hash=h,task_goal=b["task"],initial_observation=b["initial_observation"],executed_history=b["executed_history"],latest_observation=b["latest_observation"],actual_action=cmd,actual_feedback=obs["raw_environment_observation"],visible_feedback=obs["visible_observation"],explicit_no_effect=bool(r["y_no_effect"]),observed_terminal_outcomes=outcomes,
                source_receipt_refs=dict(transition_id=k,input_id=inp,receipt_sha256=pr["receipt_sha256"],episode_hashes=sorted(eh for eh,_ in ref)))
    bank=sorted(examples.values(),key=lambda v:(v["decision_state_id"],v["experience_id"]))
    assert len(bank)==10036
    meta=dict(source="UV_N",learning_games=sorted(learn),conditions=len(bank),exact_states=len(groups),multi_action_states=sum(len(s)>1 for s in groups.values()),multi_action_games=len({r["source_game_id"] for r in bank if len(groups[r["decision_state_id"]])>1}),action_count_histogram=dict(sorted(Counter(map(len,groups.values())).items())),explicit_no_effect=sum(r["explicit_no_effect"] for r in bank),mixed_outcomes=sum(len(r["observed_terminal_outcomes"])==2 for r in bank),source_episodes=len(episodes),excluded_diagnostic_game_or_opening_overlap=0,excluded_N_game_or_opening_overlap=0,transition_source_sha256=fh(E[7]/"transition_dataset.jsonl.gz"),episode_source_sha256=fh(E[7]/"source_episode_index.jsonl.gz"))
    return bank,meta,episodes
def main():
    bank,m,refs=build();gzrows(OUT/"action_experience_bank.jsonl.gz",bank);gzrows(OUT/"source_receipt_locators.jsonl.gz",(dict(episode_hash=h,locators=r) for h,r in sorted(refs.items())))
    locked(OUT/"action_memory_manifest.json",dict(**m,files=files([OUT/x for x in ("action_experience_bank.jsonl.gz","source_receipt_locators.jsonl.gz")])));print({k:v for k,v in m.items() if k!="learning_games"},flush=True)
if __name__=="__main__":main()
