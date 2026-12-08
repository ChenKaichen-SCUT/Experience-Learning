"""Outcome-blind, untrained annotator. Every generated judgment is retained verbatim."""

import json
import re
from common2 import HERE, ONE, OUT, WORK, configure_model, digest, fixed, jsonl, packed, prior_inputs, read, save, sources


def visible(kind, source, target=None):
    data = {"source_task": source["task_description"], "source_interaction": source["trajectory_text"]}
    if kind == "source":
        data["source_final_success"] = source["success"]
    else:
        data["target_task"] = target["official_task"].splitlines()[-1]
        data["target_initial_observation"] = target["initial_observation"]
    return data


def make_request(kind, data, prompts):
    from alf0_model import ALIAS
    return dict(model=ALIAS, messages=[{"role": "system", "content": prompts[kind]},
                                      {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
                stream=False, temperature=0, top_k=1, top_p=1, min_p=0, repeat_penalty=1, seed=42,
                cache_prompt=False, max_tokens=-1, chat_template_kwargs={"enable_thinking": False})


def inputs():
    src = sources()
    prompts = read(HERE / "blind_prompts.json")
    for hid, s in src.items():
        data = visible("source", s)
        yield "source", hid, None, data, make_request("source", data, prompts)
    for cohort in ("U", "V"):
        games, resets, _ = prior_inputs(cohort)
        for g in games:
            tid = g["task_id"]
            target = dict(official_task=g["official_task"], initial_observation=resets[tid]["observation"])
            for hid, s in src.items():
                if s["task_type"] == g["task_type"]:
                    data = visible("compatibility", s, target)
                    yield "compatibility", hid, tid, data, make_request("compatibility", data, prompts)


def parse(kind, data, raw, finish):
    result = dict(parse_status="invalid", label="uncertain", parsed=None, evidence=[])
    match = re.fullmatch(r"`{3}(?:json)?\s*(.*?)\s*`{3}", raw.strip(), flags=re.DOTALL | re.IGNORECASE)
    try:
        obj = json.loads(match.group(1) if match else raw)
    except (ValueError, TypeError):
        return result
    result["parsed"] = obj
    if not isinstance(obj, dict) or finish != "stop":
        return result

    def strings(values):
        return isinstance(values, list) and all(isinstance(v, str) for v in values)

    def evidence(values, side):
        if not strings(values):
            return False
        texts = [v for k,v in data.items() if k.startswith(side) and isinstance(v, str)]
        for quote in values:
            result["evidence"].append(dict(side=side, quote=quote, exact=bool(quote) and any(quote in t for t in texts)))
        return True

    if kind == "source":
        label = obj.get("coverage")
        ok = label in ("complete", "partial", "uncertain") and strings(obj.get("conditions")) and strings(obj.get("nonportable"))
        goals = obj.get("goals")
        ok = ok and isinstance(goals, list) and bool(goals) and all(
            isinstance(g, dict) and isinstance(g.get("goal"), str)
            and g.get("status") in ("demonstrated", "satisfied_unshown", "unknown") and evidence(g.get("evidence"), "source")
            for g in goals)
    else:
        label = obj.get("judgment")
        ok = label in ("helpful", "misleading", "uncertain") and strings(obj.get("related_processes")) and isinstance(obj.get("inference"), str)
        cond = obj.get("conditions")
        ok = ok and isinstance(cond, list) and all(
            isinstance(c, dict) and isinstance(c.get("condition"), str) and c.get("status") in ("supported", "contradicted", "unknown")
            and evidence(c.get("source_evidence"), "source") and evidence(c.get("target_evidence"), "target") for c in cond)
    if ok:
        result.update(parse_status="valid", label=label)
    return result


def generate_one(model, folder, request):
    from capacity import confirmed_boundary
    previous = sorted(folder.glob("error-*.json"))
    failure = next((read(p) for p in previous if confirmed_boundary(read(p))), None)
    if failure is None:
        try:
            receipt = model.generate(folder, request["messages"], cold=True)
        except (RuntimeError, ValueError):
            failures = [read(p) for p in sorted(folder.glob("error-*.json"))]
            failure = next((r for r in failures if confirmed_boundary(r)), None)
            if failure is None:
                raise
        else:
            assert read(folder / "request.json") == request and receipt["request_sha256"] == digest(request)
            return dict(request=request, **receipt)
    assert read(folder / "request.json") == request and failure["request_sha256"] == digest(request)
    return dict(request=request, request_sha256=digest(request), response=failure["response"],
                seconds=failure["seconds"], native_capacity_receipt=failure)


def run_blind():
    from common2 import filehash
    lock = read(OUT / "freeze.json")
    assert filehash(HERE / "blind_prompts.json") == lock["code"]["blind_prompts.json"]
    manifest = read(OUT / "intervention_manifest.json")
    jobs = list(inputs())
    assert [[k, h, t, digest(req)] for k,h,t,data,req in jobs] == manifest["blind_requests"]
    model = configure_model()
    source_count = sum(k == "source" for k, *_ in jobs)
    cache, groups = {}, {"source": [], "compatibility": []}
    with model.serving():
        assert read(OUT / "model_runtime.json") == read(ONE / "model_runtime.json")
        for i, (kind, hid, tid, data, req) in enumerate(jobs, 1):
            key = digest(req)
            if key not in cache:
                receipt = generate_one(model, WORK / "blind" / key, req)
                body = receipt["response"] or {}
                choice = (body.get("choices") or [{}])[0]
                raw = (choice.get("message") or {}).get("content") or ""
                annotation = parse(kind, data, raw, choice.get("finish_reason"))
                cache[key] = dict(**receipt, raw_output=raw, finish_reason=choice.get("finish_reason"), **annotation)
            groups[kind].append(dict(source_trajectory_id=hid, target_task_id=tid, **cache[key]))
            if i % 25 == 0 or i == len(jobs):
                print(f"Blind records {i}/{len(jobs)}, unique requests {len(cache)}", flush=True)
            if i == source_count or i == len(jobs):
                name = "source_experience_analysis" if kind == "source" else "target_compatibility_analysis"
                jsonl(OUT / (name + ".jsonl"), groups[kind])
    fixed(OUT / "blind_complete.json", dict(freeze_sha256=filehash(OUT / "freeze.json"), unique_requests=len(cache),
          logical_records=len(jobs), files={f: filehash(OUT / f) for f in
          ("source_experience_analysis.jsonl", "target_compatibility_analysis.jsonl")}))
