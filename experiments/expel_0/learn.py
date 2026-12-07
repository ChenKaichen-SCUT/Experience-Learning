"""Sequential official critique calls with restartable, atomic rule updates."""

from collections import Counter
from copy import deepcopy

from expel_paths import OUT, WORK, jsonl, lines, packed, read, save, sha, write
from model import generate
import upstream as official


class Changes(list):
    """Observe mutations made by the unmodified updater."""

    def __init__(self, old):
        super().__init__(map(tuple, old))
        self.events = []

    def __setitem__(self, index, value):
        self.events.append(dict(index=index+1, before=self[index], after=value))
        super().__setitem__(index, value)

    def append(self, value):
        self.events.append(dict(index=len(self)+1, before=None, after=value))
        super().append(value)


def update(raw, before):
    parsed = official.rules.parse_rules(raw.strip())
    audit = Changes(before)
    rejected = []
    for line in raw.splitlines():
        if line.strip() and not official.rules.parse_rules(line):
            rejected.append(dict(stage="parser", text=line))
    for op, text in parsed:
        kind = op.split()[0]
        exists = official.rules.is_existing_rule(before, text)
        if (kind == "ADD" and exists) or (kind in ("REMOVE", "AGREE") and not exists):
            rejected.append(dict(stage="updater", operation=[op,text], reason="existing-rule substring test"))
        if kind == "EDIT" and not exists and (len(op.split())==1 or int(op.split()[1])>len(before)):
            rejected.append(dict(stage="updater", operation=[op,text], reason="missing target index"))
    try:
        after = official.rules.update_rules(audit, deepcopy(parsed), list_full=len(before)>=15)
    except (IndexError, TypeError, ValueError) as exc:
        return dict(parsed_operations=parsed, rejected_operations=rejected, rules_after=before,
                    update_exception=repr(exc), unapplied_partial_events=audit.events, changes=[])
    for i, item in enumerate(audit, 1):
        if item[1] <= 0:
            audit.events.append(dict(index=i, before=item, after=None))
    return dict(parsed_operations=parsed, rejected_operations=rejected, rules_after=after,
                update_exception=None, changes=audit.events)


def extract():
    pool = {r["trajectory_id"]:r for r in lines(OUT / "experience_pool.jsonl")}
    plan = read(OUT / "learning_plan.json")["calls"]
    state, history = [], []
    for call in plan:
        sources = [pool[tid] for tid in call["trajectory_ids"]]
        if call["stage"] == "compare":
            a,b = sources
            assert a["game_id"] == b["game_id"] and a["reset_sha256"] == b["reset_sha256"] and a["success"] and not b["success"]
            positive, negative, task = a["trajectory_text"], b["trajectory_text"], a["task_description"]
        else:
            assert all(r["success"] for r in sources)
            positive = "\n\n".join(r["task_description"]+"\n"+r["trajectory_text"] for r in sources)
            negative = task = None
        messages = official.critique_prompt(positive.strip(), negative.strip() if negative else None, task, state)
        assert all(r["trajectory_text"] in messages[0]["content"] for r in sources)
        path = WORK / "learning" / call["call_id"]
        final = path / "checkpoint.json"
        signature = sha(packed([call,messages,state]))
        if final.exists():
            row = read(final)
            assert row["signature"] == signature
        else:
            receipt = generate(path, messages)
            body = receipt["response"]
            raw = body["choices"][0]["message"]["content"]
            row = dict(**call, signature=signature, messages=messages, raw_model_output=raw,
                       request=read(path/"request.json"), response=body, seconds=receipt["seconds"],
                       usage=body["usage"], rules_before=state, **update(raw,state))
            save(final, row)
        state = row["rules_after"]
        history.append(row)
        jsonl(OUT / "learning_trace.jsonl", history)
        print(f'{call["call_id"]} {call["stage"]}: {len(state)} rules', flush=True)
    save(OUT / "final_rules.json", dict(rules=state, trace_sha256=sha(packed(history)),
         calls=len(history), stages=Counter(r["stage"] for r in history)))
    write(OUT / "final_rules.md", ("# ExpeL-0 学习所得规则\n\n" + "\n".join(
        f"{i}. **{n} 票**　{text}" for i,(text,n) in enumerate(state,1))+"\n").encode())
