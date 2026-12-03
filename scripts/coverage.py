"""Check frozen manual contents and context assembly without running an agent."""

import ast
import json
import re
from collections import Counter

from common import ART, CODE, FAMILIES, PROTO, REPORT, jsonl, read, sha, table


def fixed_stages():
    source = CODE / "src/search_ttl/experience/staged_playbook.py"
    node = next(
        n
        for n in ast.parse(source.read_text(encoding="utf-8")).body
        if isinstance(n, ast.AnnAssign) and n.target.id == "STAGES"
    )
    return ast.literal_eval(node.value)


def finder_entries(text):
    blocks = re.split(r"(?=^\[[FVD]-\d+\]\s*::|^##\s)", text, flags=re.M)
    entries = {}
    for block in blocks:
        m = re.match(r"^\[([FVD]-\d+)\]\s*::", block)
        if m:
            if m[1] in entries:
                raise ValueError("Duplicate playbook ID")
            entries[m[1]] = block.strip()
    return entries


def public_inventory(model, entries):
    result = []
    for key, (scope, stage, code, raw, desc) in entries.items():
        result.append(
            dict(
                model=model,
                entry_id=key,
                kind=scope,
                stage=stage,
                author_family=code,
                applicability=desc[0],
                recommended_action=desc[1],
                caveat=desc[2],
                original_tool="search"
                if stage != "DECIDE"
                else "existing evidence; search if needed",
                text_sha256=sha(raw.encode("utf-8")),
                text_hash_definition="UTF-8 / LF / trimmed outer whitespace",
                case_level_applicability="unknown",
            )
        )
    return result


def inventory_playbooks(buffers, exp_groups, paper):
    notes = read(PROTO / "entry_notes.json")
    stages = fixed_stages()
    manual, indexed, lookup = [], [], {}
    exp = {
        (r["model"], r["method"], r["level"], r["entry_id"]): r
        for r in buffers["experience"]
    }
    for folder in sorted((ART / "experience").iterdir()):
        model = folder.name
        ace = (folder / "ace.txt").read_text(encoding="utf-8")
        ace_ids = re.findall(r"^\[([a-zA-Z]+-\d+)\]", ace, flags=re.M)
        if len(set(ace_ids)) != len(ace_ids):
            raise ValueError("Duplicate ACE manual ID")
        layers = {}
        for level in ("e1", "e2"):
            lines = (folder / f"{level}.jsonl").read_text(encoding="utf-8").splitlines()
            layers[level] = [json.loads(line)["id"] for line in lines if line.strip()]
            if len(layers[level]) != len(set(layers[level])):
                raise ValueError("Duplicate HiExp manual ID inside a level")
        text = (folder / "finder.md").read_text(encoding="utf-8")
        bullets = finder_entries(text)
        for name, s in stages.items():
            if s["title"] not in text or not all(d in text for d in s["desc"]):
                raise ValueError(f"Skeleton differs: {model}/{name}")
        if (model, "finder") in exp_groups:
            for a, keys in (
                ("ace", {("", i) for i in ace_ids}),
                ("finder", {("", i) for i in bullets}),
                ("hiexp", {(k, i) for k, ids in layers.items() for i in ids}),
            ):
                if set(exp_groups[model, a]) != keys:
                    raise ValueError(f"Manual and taxonomy IDs differ for {model}/{a}")
            for bid, item in bullets.items():
                row = exp[model, "finder", "", bid]
                if " ".join(item.split()) != " ".join(
                    row["entry_text_if_present"].split()
                ):
                    raise ValueError(
                        f"Taxonomy and manual disagree on entry {model}/{bid}"
                    )
        stage_counts = Counter(b[0] for b in bullets)
        parts = [
            len(ace_ids),
            sum(map(len, layers.values())),
            len(bullets),
            *(stage_counts[x] for x in "FVD"),
        ]
        manual.append(
            dict(
                model=model,
                file_count=4,
                ace=parts[0],
                hiexp_e1=len(layers["e1"]),
                hiexp_e2=len(layers["e2"]),
                finder=parts[2],
                stage_fvd=parts[3:],
                table3=paper["table3"][model],
                matches_table3=parts == paper["table3"][model],
                taxonomy_present=(model, "finder") in exp_groups,
                fixed_preambles_matched=3,
            )
        )
        if model == "deepseek":
            if set(notes["entries"]) != set(bullets):
                raise ValueError(
                    "Semantic inventory does not cover all DeepSeek learned entries"
                )
            for name, s in stages.items():
                raw = "\n".join(["## " + s["title"], *s["desc"]])
                lookup["STATIC-" + name] = (
                    "fixed",
                    name,
                    None,
                    raw,
                    notes["skeleton"][name],
                )
            for bid, raw in bullets.items():
                row = exp[model, "finder", "", bid]
                lookup[bid] = (
                    "learned",
                    row["stage_or_section"],
                    row["abbreviation"],
                    raw,
                    notes["entries"][bid],
                )
            indexed = public_inventory(model, lookup)
    jsonl(REPORT / "experience_inventory.redacted.jsonl", indexed)
    return manual, indexed


def coverage(exp_groups, configs, entries):
    out = []
    for (model, method), labels in exp_groups.items():
        dist = Counter(labels.values())
        residual = Counter(configs[model, "finder"].values())
        for fam in [
            *FAMILIES,
            "UNKNOWN",
            *sorted((dist.keys() | residual.keys()) - set(FAMILIES) - {"UNKNOWN"}),
        ]:
            matches = [
                r["entry_id"]
                for r in entries
                if r["kind"] == "learned" and r["author_family"] == fam
            ]
            out.append(
                dict(
                    model=model,
                    method=method,
                    family=fam,
                    entries=dist[fam],
                    entries_total=len(labels),
                    entries_pct=round(100 * dist[fam] / len(labels), 4),
                    finder_residual=residual[fam],
                    finder_failed=sum(residual.values()),
                    finder_composition_pct=round(
                        100 * residual[fam] / sum(residual.values()), 4
                    ),
                    deepseek_finder_entry_ids=" ".join(matches)
                    if (model, method) == ("deepseek", "finder")
                    else "",
                    single_failure_action_match="unobservable_no_trajectory_reason",
                )
            )
    table(REPORT / "coverage_review.csv", out[0].keys(), out)
