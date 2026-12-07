"""Close an attempt only on an actual native backend capacity receipt.

The frozen actor raises after saving such a response. Reconcile that durable
record and replay only confirmed environment actions. No retry, shortening,
invented action, or model generation is part of reconciliation.
"""

from expel_paths import (
    ARMS,
    CONTEXT,
    OUT,
    WORK,
    filehash,
    lines,
    packed,
    read,
    save,
    sha,
)
from environment import UnseenWorker
from evaluate import episode, evaluate, freeze
import upstream as off


def confirmed_boundary(error):
    body = error.get("response")
    if body is not None:
        return (
            body["choices"][0]["finish_reason"] == "length"
            and body["usage"]["total_tokens"] >= CONTEXT - 1
        )
    return (
        error.get("input_tokens", 0) >= CONTEXT
        and "context" in error.get("error", "").lower()
        and "400" in error.get("error", "")
    )


def reconcile(worker, folder, error_file, game, proof, arm, selected, signature):
    error = read(error_file)
    assert confirmed_boundary(error)
    reset = worker.reset(game)
    assert sha(packed(reset)) == proof["reset_sha256"]
    steps, completed = [], {}
    for checkpoint in sorted(folder.glob("step-*.json")):
        step = read(checkpoint)
        assert worker.call("step", command=step["dispatched"]) == step["environment"]
        step["environment_seconds"] = None
        steps.append(step)
        completed.update((i, step["step"]) for i in step["model_call_indices"])
    last = steps[-1]["environment"] if steps else reset
    assert not last["won"] and not last["done"]
    calls, refused = [], []
    for i, path in enumerate(sorted(folder.glob("call-*")), 1):
        req = read(path / "request.json")
        number = completed.get(i, len(steps) + 1)
        if path == error_file.parent:
            assert (
                req["max_tokens"] == -1 and sha(packed(req)) == error["request_sha256"]
            )
            if error["response"] is None:
                refused.append(dict(step=number, request=req, receipt=error))
                continue
            calls.append(
                dict(
                    step=number,
                    request=req,
                    response=error["response"],
                    seconds=error["seconds"],
                    parsed_type="native_context_exhausted",
                    parsed_message=None,
                )
            )
        else:
            rec = read(path / "response.json")
            body = rec["response"]
            assert rec["request_sha256"] == sha(packed(req))
            output = body["choices"][0]["message"]["content"].strip().replace("\n", "")
            msg, kind, _ = off.alf.LLM_PARSER(output, number, False)
            calls.append(
                dict(
                    step=number,
                    request=req,
                    response=body,
                    seconds=rec["seconds"],
                    parsed_type=kind,
                    parsed_message=msg.content,
                )
            )
    row = dict(
        arm=arm,
        task_id=game["task_id"],
        game_id=game["game_id"],
        task_type=game["task_type"],
        freeze_id=signature,
        initial=reset,
        success=last["won"],
        termination_reason="native_context_exhausted",
        env_steps=len(steps),
        calls=len(calls),
        attempted_model_requests=len(calls) + len(refused),
        input_tokens=sum(c["response"]["usage"]["prompt_tokens"] for c in calls),
        output_tokens=sum(c["response"]["usage"]["completion_tokens"] for c in calls),
        seconds=error_file.stat().st_mtime
        - (folder / "call-001/request.json").stat().st_mtime,
        timing_basis="first original request write to terminal capacity receipt, excluding initial reset; prefix environment timings unavailable",
        used_rules=arm in ("E2", "E3"),
        selected_ids=selected,
        trajectory=steps,
        model_calls=calls,
        unexecuted_call_indices=[
            i for i in range(1, len(calls) + 1) if i not in completed
        ],
        refused_requests=refused,
        native_capacity_receipt=error,
    )
    save(folder / "result.json", row)
    return row


def reconcile_pending():
    games = {g["task_id"]: g for g in read(OUT / "test_manifest.json")["games"]}
    resets = read(OUT / "test_resets.json")
    retrieval = {q["query_task_id"]: q for q in lines(OUT / "retrieval_trace.jsonl")}
    pending = []
    for path in sorted((WORK / "evaluation").glob("*/*/call-*/error-*.json")):
        folder = path.parent.parent
        if not (folder / "result.json").exists() and confirmed_boundary(read(path)):
            pending.append((folder, path))
    if not pending:
        return 0
    signature = freeze()
    with UnseenWorker("native-capacity-replay") as worker:
        for folder, path in pending:
            if (folder / "result.json").exists():
                continue
            arm, tid = folder.parent.name, folder.name
            g = games[tid]
            selected = (
                retrieval[tid]["selected_trajectory_ids"]
                if arm in ("E1", "E3")
                else [f"static/{g['task_type']}/{i}" for i in range(2)]
            )
            row = reconcile(
                worker, folder, path, g, resets[tid], arm, selected, signature
            )
            save(
                OUT / "diagnostics" / f"capacity_{arm}_{tid}.json",
                dict(
                    arm=arm,
                    task_id=tid,
                    original_request_sha256=read(path)["request_sha256"],
                    terminal_error_sha256=filehash(path),
                    reconciler_sha256=filehash(__file__),
                    replayed_environment_steps=row["env_steps"],
                    additional_model_calls=0,
                    eligible_arms=list(ARMS),
                    frozen_inputs_sha256=signature,
                ),
            )
            print(f"{arm} {tid}: original native capacity failure retained", flush=True)
    return len(pending)


def evaluate_all():
    reconcile_pending()
    while True:
        try:
            evaluate()
            return
        except (RuntimeError, ValueError):
            if not reconcile_pending():
                raise


def repeat_episode(worker, game, proof, arm, rules, query, signature, root):
    folder = root / arm / game["task_id"]

    def failure_receipt():
        return next(
            (
                p
                for p in sorted(folder.glob("call-*/error-*.json"))
                if confirmed_boundary(read(p))
            ),
            None,
        )

    terminal = failure_receipt()
    if terminal is None or (folder / "result.json").exists():
        try:
            return episode(worker, game, proof, arm, rules, query, signature, root)
        except (RuntimeError, ValueError):
            terminal = failure_receipt()
            if terminal is None:
                raise
    selected = (
        query["selected_trajectory_ids"]
        if arm in ("E1", "E3")
        else [f"static/{game['task_type']}/{i}" for i in range(2)]
    )
    return reconcile(worker, folder, terminal, game, proof, arm, selected, signature)
