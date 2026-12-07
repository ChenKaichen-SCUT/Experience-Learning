"""Execute selected definitions from immutable official Git blobs.

Only the imports/legacy dependency graph are replaced. The function bodies, prompt
constants, example strings and parser regexes are compiled directly from the commit.
"""

import __future__
from abc import abstractmethod
import ast
from copy import deepcopy
from functools import lru_cache
import math
import random
import re
import subprocess
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import HumanMessagePromptTemplate, SystemMessagePromptTemplate

from expel_paths import EXPEL, WORK


@lru_cache
def source(path):
    return subprocess.check_output(["git", "-C", str(WORK / "upstream"), "show", f"{EXPEL}:{path}"])


def load(path, names, scope, owner=None):
    body = ast.parse(source(path)).body
    if owner:
        body = next(n.body for n in body if isinstance(n, ast.ClassDef) and n.name == owner)
    nodes = []
    found = set()
    for n in body:
        name = getattr(n, "name", None)
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            name = n.targets[0].id
        if name in names:
            nodes.append(n)
            found.add(name)
    assert found == set(names), (path, set(names) - found)
    code = compile(ast.Module(nodes, []), path, "exec", flags=__future__.annotations.compiler_flag)
    exec(code, scope)
    return SimpleNamespace(**{name: scope[name] for name in names})


scope = dict(re=re, math=math, deepcopy=deepcopy, abstractmethod=abstractmethod, HumanMessage=HumanMessage, AIMessage=AIMessage,
             HumanMessagePromptTemplate=HumanMessagePromptTemplate,
             SystemMessagePromptTemplate=SystemMessagePromptTemplate)
load("memory/episode.py", ["Trajectory"], scope)
system = load("prompts/templates/system.py", ["system_template", "system_message_prompt"], scope)
human = load("prompts/templates/human.py", [
    "human_instruction_fewshots_template", "human_instruction_fewshot_message_prompt",
    "human_task_template", "human_task_message_prompt", "FORMAT_RULES_OPERATION_TEMPLATE",
    "CRITIQUE_SUMMARY_SUFFIX", "human_critique_existing_rules_all_success_template",
    "human_all_success_existing_rules_critique", "human_critique_existing_rules_template",
    "human_existing_rules_critique", "HUMAN_CRITIQUES", "RULE_TEMPLATE"], scope)
alf = load("prompts/alfworld.py", [
    "d", "PREFIXES", "FEWSHOTS", "SYSTEM_INSTRUCTION", "human_instruction_template",
    "HUMAN_INSTRUCTION", "SYSTEM_CRITIQUE_EXISTING_RULES_INSTRUCTION",
    "SYSTEM_CRITIQUE_ALL_SUCCESS_EXISTING_RULES_INSTRUCTION", "LLM_PARSER",
    "OBSERVATION_FORMATTER", "STEP_STRIPPER"], scope)
rules = load("agent/expel.py", ["parse_rules", "update_rules", "retrieve_rule_index", "is_existing_rule"], scope)
expel = load("agent/expel.py", ["_build_critique_prompt", "insert_before_task_prompt"], scope, "ExpelAgent")
utils = load("utils.py", ["ENV_NAMES", "TASK_ENV_NAMES", "get_env_name_from_gamefile", "get_env_name_from_task"], scope)
base = load("agent/base.py", ["after_step", "remove_task_suffix"], scope, "BaseAgent")
scope["BaseAgent"] = base
react = load("agent/react.py", ["step", "collapse_prompts", "_build_agent_prompt", "_build_fewshot_prompt"], scope, "ReactAgent")
world = load("envs/alfworld/alfworld.py", ["process_observation"], scope)
world_step = load("envs/alfworld/alfworld.py", ["step"], scope, "AlfworldEnv").step


def success_batches(first, game_count, seed):
    rng = random.Random(seed)
    divide = load("utils.py", ["random_divide_list"], dict(scope, random=rng)).random_divide_list
    # create_rules recreates and reshuffles the representative list once per training ID.
    for _ in range(game_count):
        chunks = divide(list(first), 8)
    return chunks


def critique_prompt(positive, negative, task, rule_state):
    agent = SimpleNamespace(
        system_prompt=system.system_message_prompt, human_critiques=human.HUMAN_CRITIQUES,
        system_critique_instructions={
            "compare_existing_rules": alf.SYSTEM_CRITIQUE_EXISTING_RULES_INSTRUCTION,
            "all_success_existing_rules": alf.SYSTEM_CRITIQUE_ALL_SUCCESS_EXISTING_RULES_INSTRUCTION},
        critique_summary_suffix=human.CRITIQUE_SUMMARY_SUFFIX, max_num_rules=10,
        rule_items_with_count=rule_state)
    messages = expel._build_critique_prompt(agent, positive, negative, [r[0] for r in rule_state], task)
    return wire(react.collapse_prompts(agent, messages))


def wire(messages):
    assert all(isinstance(m, HumanMessage) for m in messages)
    return [{"role": "user", "content": m.content} for m in messages]
