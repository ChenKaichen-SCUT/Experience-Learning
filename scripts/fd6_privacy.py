"""Check public exports without printing credentials, private actor text, references or corpus contents."""

import json

from common import ROOT, read
from fd6_paths import FD, P, digest
from fd6_release import paths


def audit():
    public = paths()
    secret = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip().encode()
    inputs = [read(p)["question"] for p in (FD / "cases").glob("*.input.json")]
    targets = [read(p)["target"] for p in (FD / "scoring").glob("*.gold.json")]
    for p in public:
        val = p.read_bytes()
        if secret in val:
            raise ValueError("Credential found in " + p.name)
        if any(
            q.encode() in val or json.dumps(q, ensure_ascii=False)[1:-1].encode() in val
            for q in inputs
        ):
            raise ValueError("Private benchmark question found in " + p.name)
    samples = {
        v[:100].encode()
        for p in (FD / "http").glob("*.response.json")
        for r in [read(p)]
        for c in r.get("choices", [])
        for v in [c["message"].get("reasoning_content") or ""]
        if len(v) > 100
    }
    # Raw public data are predominantly SHA receipts. Scan narrative and generated assets for private wire fragments.
    for p in public:
        if p.suffix in (".md", ".txt", ".py") or "assets" in p.parts:
            val = p.read_bytes()
            if any(s in val for s in samples):
                raise ValueError("Private provider fragment in " + p.name)
    files = 0
    for a in "ABC":
        asset = read(FD / "final_assets" / (a + "-deployment.json"))
        assert digest(asset) == read(P / "asset_freeze.json")["arm_sha256"][a]
        base = ROOT / "assets/fd6" / a
        for i, exp in enumerate(asset["experience"], 1):
            assert (base / f"experience-{i}.md").read_bytes() == exp.encode()
        for n, t in asset["tools"].items():
            assert (base / (n + ".py")).read_bytes() == t["code"].encode()
            assert read(base / (n + ".schema.json")) == {
                k: t[k] for k in ("name", "description", "parameters")
            }
        for p in base.glob("*"):
            if p.is_file():
                text = p.read_text(encoding="utf8").casefold()
                if any(g.casefold() in text for g in targets if len(g.strip()) > 12):
                    raise ValueError(
                        "Literal benchmark field in reusable asset: " + p.name
                    )
                files += 1
    return {
        "verbatim_questions_checked": len(inputs),
        "secret_checked_without_export": True,
        "private_reasoning_prefixes_checked": len(samples),
        "frozen_model_files_matched_to_bytes": files,
        "published_input_question_hits": 0,
        "published_private_prefix_hits": 0,
    }
