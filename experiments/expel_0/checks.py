"""Check engineering invariants using sealed data and a single scripted ReAct turn."""

from expel_paths import OUT, WORK, lines, read, save
from evaluate import Actor, World
import upstream as off


def preflight():
    pool = lines(OUT/"experience_pool.jsonl")
    history = lines(OUT/"learning_trace.jsonl")
    state = []
    for row in history:
        assert row["rules_before"]==state
        from learn import update
        again = update(row["raw_model_output"],state)["rules_after"]
        state = [[text,n] for text,n in again]
        assert row["rules_after"]==state and row["usage"]["completion_tokens"]>0
    assert state==read(OUT/"final_rules.json")["rules"]
    catalog = read(OUT/"retrieval_catalog.json")["docs"]
    ids = {t["id"] for d in catalog for t in d["trajectories"]}
    assert {r["trajectory_id"] for r in pool if r["success"]}=={t for t in ids if not t.startswith("static/")}
    games = read(OUT/"test_manifest.json")["games"]
    queries = lines(OUT/"retrieval_trace.jsonl")
    assert [q["query_task_id"] for q in queries]==[g["task_id"] for g in games]
    assert not {r["game_id"] for r in pool}.intersection(q["query_game_id"] for q in queries)
    raw = read(OUT/"grammar_smoke.json")["results"]
    assert not raw[0]["result"]["won"] and raw[1]["result"]["won"]
    g=games[0]
    resets=read(OUT/"test_resets.json")

    class Stub:
        def call(self, op, command):
            assert op=="step" and command=="move cup 1 to desk 1"
            return dict(observation="Environment receipt", won=True, done=True)

    for arm in ("E0","E1","E2","E3"):
        actor=Actor(World(Stub()),WORK,g,resets[g["task_id"]],arm,state,queries[0]["selected_trajectory_contents"])
        answers=iter(["think: First place the cup.","> put cup 1 on desk 1"])
        actor.prompt_agent=lambda: next(answers)
        off.react.step(actor)
        assert actor.env.reward and actor.env.terminated and actor.curr_step==2
    save(OUT/"preflight.json",dict(verified_source_trajectories=len(pool), replayed_rule_updates=len(history),
         identical_official_resets=sum(r["matches_official_task"] for r in resets.values()), test_instances=len(games),
         successful_candidate_ids=len(ids), checked_arm_switches=4, thought_then_action=True,
         put_mapping_verified_on_alf0=True, initial_model_state="no learned rules", test_time_updates=False))
