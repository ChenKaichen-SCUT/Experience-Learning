"""Offline actor-wire, branch isolation, billing, and publication checks."""

import re

from fd9_common import FD, LOCAL, ROOT, A, P, R, digest, lock, manifest, read, sha


def engineering(runs, records, ops, *, only_source=False, destination=R):
    from fd9_common import question, upstream, verified_asset

    upstream()
    from search_ttl.agent.prompts import render_user_prompt

    if only_source:
        assert all(r["phase"].startswith("source-") for r in runs)
        frozen = {
            "arms": {
                "K": {
                    "system_sha256": read(P / "config.redacted.json")["system_sha256"][
                        "K"
                    ]
                }
            }
        }
    else:
        frozen = verified_asset()
    provider = read(FD / "system/provider_identity.json")
    recovery = read(P / "admission_recovery.json")
    initial = records[: recovery["settled_before_resume"]]
    assert (
        digest([(x["id"], x["request_sha256"], x["response_sha256"]) for x in initial])
        == recovery["prior_request_receipt_digest"]
    )
    assert all(
        not any(x["id"] == ident for x in initial)
        and sum(x["id"] == ident and x["status"] == "ok" for x in records) == 1
        for ident in recovery["original_unsent"]
    )
    disp = 0
    deny = 0
    first = 0
    terminal = 0
    unknown = 0
    ids = {x["id"]: x for x in records}
    first_user_per_case = {}
    for run in runs:
        rid = run["run"]
        rphase = run["phase"]
        turns = run["decisions"]
        observed = {}
        pending_originals = set()
        nd = {d["call"] for d in run["denials"]}
        mapped = {}
        for o in run["ops"]:
            rec = read(FD / "receipts" / (o["id"] + ".json"))
            callid = rec["request"]["call_id"]
            mapped[(o["turn"], callid)] = rec["text"]
        assert len(mapped) == len(run["ops"])
        for d in turns:
            original = next(
                (
                    i
                    for i in (d["id"], d["id"] + "-technical")
                    if i in ids
                    and (FD / "http" / (i + ".response.json")).exists()
                    and digest(read(FD / "http" / (i + ".response.json")))
                    == d["response"]
                ),
                None,
            )
            assert original is not None
            req = read(FD / "http" / (original + ".request.json"))
            resp = read(FD / "http" / (original + ".response.json"))
            messages = req["messages"]
            assert (
                digest(messages) == d["prefix"]
                and req["model"] == provider["model"]
                and resp["system_fingerprint"] == provider["fingerprint"]
            )
            assert (
                sha(messages[0]["content"].encode())
                == frozen["arms"][run["arm"]]["system_sha256"]
            )
            assert (
                "enabled" == req["thinking"]["type"]
                and req["top_p"] == 0.95
                and req["reasoning_effort"] == "low"
            )
            if d["turn"] == 1:
                expected = render_user_prompt(question(run["case"]), template="bcp")
                assert messages[1]["content"] == expected
                user_hash = sha(expected.encode())
                assert (
                    first_user_per_case.setdefault(run["case"], user_hash) == user_hash
                )
                assert [m["role"] for m in messages] == ["system", "user"] and digest(
                    messages
                ) == run["base_sha256"]
                first += 1
            # A returned tool message must correspond to this branch's own actual call, including over-budget denials.
            for m in messages:
                if m["role"] == "tool":
                    ident = m["tool_call_id"]
                    assert (
                        observed.get(ident) == sha(m["content"].encode())
                        or digest(ident) in nd
                    )
            choice = resp["choices"][0]
            calls = choice["message"].get("tool_calls") or []
            if choice["finish_reason"] == "tool_calls":
                for c in calls:
                    key = (d["turn"], c["id"])
                    if key in mapped:
                        observed[c["id"]] = sha(mapped[key].encode())
                        disp += 1
                        pending_originals.add(key)
                    elif digest(c["id"]) in nd:
                        deny += 1
                    else:
                        raise ValueError("Unaccounted pending call in " + rid)
        assert len(pending_originals) == len(mapped)
        if run["status"] == "completed":
            d = turns[-1]
            assert d["finish"] == "stop" and not d["pending"]
            m = next(
                read(FD / "http" / (i + ".response.json"))
                for i in (d["id"], d["id"] + "-technical")
                if (FD / "http" / (i + ".response.json")).exists()
                and digest(read(FD / "http" / (i + ".response.json"))) == d["response"]
            )["choices"][0]["message"]
            assert m["content"].strip() == run["final"].strip()
        elif run["status"] == "budget_final":
            for i in (rid + "-close", rid + "-close-technical"):
                if i not in ids:
                    continue
                v = read(FD / "http" / (i + ".response.json"))
                req = read(FD / "http" / (i + ".request.json"))
                if not v.get("choices"):
                    continue
                ch = v["choices"][0]
                if (
                    ch["finish_reason"] == "stop"
                    and not ch["message"].get("tool_calls")
                    and ch["message"]["content"] == run["final"]
                ):
                    assert not req.get("tools")
                    terminal += 1
                    break
            else:
                raise ValueError("Unverified budget final")
        else:
            unknown += 1
        if rphase.startswith("source"):
            assert run["arm"] == "K"
    assert disp == len(ops)
    for f in (LOCAL / "parallel_runs/fd8/system/ready.json", FD / "system/ready.json"):
        assert read(f)["rank_window_matches"] == 5
    return lock(
        destination / "engineering_checks.json",
        {
            "offline_verification": read(FD / "system/old-verifications.json"),
            "previously_settled_cost_receipts_preserved": len(initial),
            "previously_unsent_ids_settled_once_after_resume": recovery[
                "original_unsent"
            ],
            "router_regression_receipts": read(FD / "system/router-guards.json")[
                "guards"
            ],
            "input_preflight": read(FD / "system/engineering.json"),
            "official_retriever": read(FD / "system/ready.json"),
            "reader_schema_sha256": read(P / "config.redacted.json")["schema_sha256"],
            "provider_identity": provider,
            "preflight_api_calls": read(FD / "system/format.json")["request_ids"],
            "preflight_ranked_full_wire_sha256": sha(
                read(FD / "receipts/calibration.json")["text"].encode()
            ),
            "original_source_files": len(read(P / "sources.lock.json")["resources"]),
            "validated_tool_receipts": disp,
            "authorized_over_budget_denials": deny,
            "validated_pristine_first_decisions": first,
            "questions_with_identical_official_user_text_across_started_decisions": len(
                first_user_per_case
            ),
            "validated_ordinary_budget_finals": terminal,
            "technical_final_unknown": unknown,
            "private_answer_or_cross_group_context_in_first_wire": False,
            "ids_and_response_origins_checked_on_all_actual_wires": True,
            "base": read(P / "plan.json")["base"],
        },
    )


def privacy():
    from fd9_common import gold, question

    private_secrets = []
    secret = ROOT / "api.txt"
    if secret.exists():
        private_secrets = [
            v
            for v in re.findall(
                r"sk-[A-Za-z0-9_-]{12,}", secret.read_text(encoding="utf-8-sig")
            )
        ]
    lookup = read(FD / "custodian/selected.enc.json")
    qids = {str(r["qid"]) for r in lookup.values()}
    raw_questions = []
    raw_answers = []
    raw_queries = set()
    for r in manifest()["cases"]:
        c = r["case"]
        p = FD / "cases" / (c + ".input.json")
        if p.exists():
            raw_questions.append(question(c))
        if (FD / "scoring" / (c + ".gold.json")).exists():
            raw_answers.append(gold(c))
    for p in (FD / "receipts").glob("*.json"):
        arg = read(p).get("request", {}).get("args", {})
        q = arg.get("query")
        if isinstance(q, str) and len(q.strip()) >= 26:
            raw_queries.add(q.strip())
    dest = [
        *P.rglob("*"),
        *R.rglob("*"),
        *A.rglob("*"),
        *ROOT.glob("scripts/fd9*.py"),
        *ROOT.glob("tests/test_fd9*.py"),
        ROOT / "docs/FINDER_FD9_EXPERIENCE_LEARNABILITY_GUIDE.md",
    ]
    needles = [x.casefold() for x in {*raw_questions, *raw_queries} if len(x) > 25]
    sensitive_values = {
        x.casefold()
        for x in raw_answers
        if isinstance(x, str) and len(x.strip()) >= 14 and len(x.split()) >= 2
    }
    reviewed = 0
    for p in dest:
        if not p.is_file() or p.name in ("privacy_check.json", "manifest.json"):
            continue
        src = p.read_text(encoding="utf-8-sig")
        s = src.casefold()
        reviewed += 1
        if any(secret in src for secret in private_secrets):
            raise ValueError("Credential in " + p.name)
        if any(v in s for v in needles):
            raise ValueError("Verbatim task or query in " + p.name)
        if (p.is_relative_to(R) or p.is_relative_to(A)) and any(
            v in s for v in sensitive_values
        ):
            raise ValueError("Specific answer collision in " + p.name)
        if p.suffix in (".json", ".jsonl") and re.search(
            r'"(?:question|target|reasoning_content|raw_response|api_key|authorization|total_balance|qid|exact_quote|quote)"\s*:',
            src,
        ):
            raise ValueError("Private field in " + p.name)
        if (
            p.suffix == ".md"
            and not p.is_relative_to(ROOT / "docs")
            and any(q in src for q in qids if len(q) > 10)
        ):
            raise ValueError("Raw official ID in " + p.name)
    return {
        "public_files_examined": reviewed,
        "verbatim_question_checks": len(raw_questions),
        "sufficiently_long_query_checks": len(raw_queries),
        "specific_answer_checks": len(sensitive_values),
        "credential_check": "matched locally without recording values",
        "human_review": "short answers, named entities and paraphrases reviewed separately; automated checks cannot establish absence of all semantic leakage",
    }
