"""The four arms share one policy, environment, action parser and learning freeze."""

import re
import time

from expel_paths import ARMS, HERE, OUT, WORK, filehash, game_task, jsonl, lines, packed, read, save, sha
from environment import UnseenWorker
from model import generate
import upstream as official


class World:
    step = official.world_step

    def __init__(self, worker):
        self.worker = worker
        self.curr_step, self.max_steps = 1, 20
        self.last_action, self.last_receipt = None, None
        self.terminated = self.truncated = self.reward = False

    def is_truncated(self):
        return self.curr_step > self.max_steps

    def is_terminated(self):
        return self.terminated

    def alfworld_run(self, action):
        alias = re.fullmatch(r"put (\w+\s*\d+) in/on (\w+\s*\d+)",action)
        dispatched = f"move {alias[1]} to {alias[2]}" if alias else action
        start = time.perf_counter()
        reply = self.worker.call("step", command=dispatched)
        self.last_receipt = dict(official_action=action, dispatched=dispatched, environment=reply,
                                 environment_seconds=time.perf_counter()-start)
        return official.world.process_observation(reply["observation"]), reply["won"], reply["done"]


class Actor:
    collapse_prompts = official.react.collapse_prompts
    _build_fewshot_prompt = official.react._build_fewshot_prompt
    insert_before_task_prompt = official.expel.insert_before_task_prompt
    remove_task_suffix = official.base.remove_task_suffix
    llm_parser = staticmethod(official.alf.LLM_PARSER)
    observation_formatter = staticmethod(official.alf.OBSERVATION_FORMATTER)
    benchmark_name, name, training = "alfworld", "alfred", False
    human_instruction = official.alf.HUMAN_INSTRUCTION
    system_instruction = official.alf.SYSTEM_INSTRUCTION
    system_prompt = official.system.system_message_prompt
    rule_template = official.human.RULE_TEMPLATE["alfworld"]

    def __init__(self, env, folder, game, reset, arm, rules, retrieved):
        self.env, self.folder = env, folder
        self.task = game_task(reset) + "___" + game["task_id"]
        self.no_rules = arm not in ("E2","E3")
        self.rules = "\n".join(f"{i}. {r[0]}" for i,r in enumerate(rules,1))
        self.fewshots = retrieved if arm in ("E1","E3") else official.alf.FEWSHOTS[game["task_type"]]
        self.human_instruction_kwargs = {"max_steps":20, "instruction":""}
        self.prompt_history, self.calls = [], []
        self.curr_step = 1
        official.react._build_agent_prompt(self)
        first = self.prompt_history[0].content
        assert all(ex in first for ex in self.fewshots)
        assert (official.human.RULE_TEMPLATE["alfworld"].format(rules=self.rules).content in first) == (not self.no_rules)

    def insert_after_task_prompt(self):
        pass

    def print_message(self, message):
        self.last_display = message.content

    def prompt_agent(self):
        self.prompt_history = self.collapse_prompts(self.prompt_history)
        path = self.folder / f"call-{len(self.calls)+1:03}"
        receipt = generate(path, official.wire(self.prompt_history), actor=True, cold=not self.calls)
        response = receipt["response"]
        raw = response["choices"][0]["message"]["content"]
        result = raw.strip("\n").strip().replace("\n","")
        message,kind,_ = self.llm_parser(result,self.curr_step,False)
        self.calls.append(dict(step=self.curr_step, request=read(path/"request.json"), response=response,
                               seconds=receipt["seconds"], parsed_type=kind, parsed_message=message.content))
        return result


def freeze():
    names = ["test_manifest.json","test_resets.json","experience_pool.jsonl","learning_plan.json",
             "final_rules.json","learning_trace.jsonl","retrieval_catalog.json","retrieval_trace.jsonl",
             "model_runtime.json","grammar_smoke.json"]
    files = {name:filehash(OUT/name) for name in names}
    for p in sorted((OUT/"index").glob("*.faiss.gz")):
        files[p.relative_to(OUT).as_posix()] = filehash(p)
    code = {p:filehash(HERE/p) for p in ("data.py","learn.py","retrieval.py","upstream.py","model.py",
                                          "environment.py","world_worker.py","evaluate.py","expel_paths.py")}
    rec = dict(files=files, source_files=code, arms=ARMS, task_order="official manifest order in all arms",
               world_seed=1729, decoding_seed=42, learning_seed=42)
    path = OUT/"evaluation_freeze.json"
    if path.exists():
        assert read(path)==rec, "Frozen evaluation inputs changed"
    else:
        save(path,rec)
    return sha(packed(rec))


def episode(worker, game, reset_proof, arm, rules, retrieval, freeze_id, root):
    folder = root / arm / game["task_id"]
    result = folder/"result.json"
    if result.exists():
        old = read(result)
        assert old["freeze_id"]==freeze_id and old["task_id"]==game["task_id"] and old["arm"]==arm
        return old
    start = time.perf_counter()
    reset = worker.reset(game)
    assert sha(packed(reset))==reset_proof["reset_sha256"]
    env = World(worker)
    actor = Actor(env,folder,game,reset,arm,rules,retrieval["selected_trajectory_contents"])
    steps = []
    while not (env.terminated or env.is_truncated()):
        step = actor.curr_step
        before = len(actor.calls)
        previous = env.last_action
        official.react.step(actor)
        evidence = dict(step=step, **env.last_receipt, model_call_indices=list(range(before+1,len(actor.calls)+1)),
                        actor_feedback=actor.last_display,
                        repeated_official_action=previous==env.last_action)
        checkpoint = folder/f"step-{step:02}.json"
        proof = {k:v for k,v in evidence.items() if k!="environment_seconds"}
        if checkpoint.exists():
            assert read(checkpoint)==proof, "Environment replay diverged"
        else:
            save(checkpoint,proof)
        steps.append(evidence)
        if env.last_receipt["environment"]["done"]:
            break
    success = steps[-1]["environment"]["won"]
    assert success == env.reward
    reason = ("environment_won" if success else "repeated_action" if steps[-1]["repeated_official_action"]
              else "max_steps" if len(steps)==20 else "environment_done")
    row = dict(arm=arm, task_id=game["task_id"], game_id=game["game_id"], task_type=game["task_type"],
               freeze_id=freeze_id, initial=reset, success=success, termination_reason=reason, env_steps=len(steps),
               calls=len(actor.calls), input_tokens=sum(c["response"]["usage"]["prompt_tokens"] for c in actor.calls),
               output_tokens=sum(c["response"]["usage"]["completion_tokens"] for c in actor.calls),
               seconds=time.perf_counter()-start, used_rules=not actor.no_rules,
               selected_ids=retrieval["selected_trajectory_ids"] if arm in ("E1","E3") else [f"static/{game['task_type']}/{i}" for i in range(2)],
               trajectory=steps, model_calls=actor.calls)
    save(result,row)
    return row


def evaluate():
    signature = freeze()
    games = read(OUT/"test_manifest.json")["games"]
    resets = read(OUT/"test_resets.json")
    rules = read(OUT/"final_rules.json")["rules"]
    retrieval = {r["query_task_id"]:r for r in lines(OUT/"retrieval_trace.jsonl")}
    with UnseenWorker("eval") as worker:
        for arm, name in ARMS.items():
            for i,g in enumerate(games,1):
                episode(worker,g,resets[g["task_id"]],arm,rules,retrieval[g["task_id"]],signature,WORK/"evaluation")
                if i%10==0 or i==len(games):
                    print(f"{arm} {i}/{len(games)}",flush=True)
            jsonl(OUT/f"eval_{name}.jsonl",(read(WORK/"evaluation"/arm/g["task_id"]/"result.json") for g in games))
