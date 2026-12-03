"""Read author labels, keep their provenance, and verify a common task universe."""

import random
from collections import Counter, defaultdict

from common import ART, FAMILIES, METHODS, MODELS, NORM, canonical, jsonl, read, sha


def field_id(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (str, int))
        or not str(value).strip()
    ):
        return None
    return str(value)


def label(raw):
    value = raw.get("abbreviation")
    if (
        raw.get("error")
        or not isinstance(value, str)
        or not value.strip()
        or value == "ERROR"
    ):
        return "UNKNOWN"
    return value  # Preserve genuinely new codes.


def reason_status(raw):
    if "reason" not in raw:
        return "absent_field"
    t = raw["reason"]
    if not isinstance(t, str) or not t.strip():
        return "empty"
    if t.strip().lower() in {
        "n/a",
        "none",
        "unknown",
        "-",
        str(raw.get("abbreviation")).lower(),
    }:
        return "placeholder"
    return "nonempty_text"  # A reviewable field, not a judgment of semantic quality.


def make_split(ids):
    if len(ids) != 830 or len(set(ids)) != 830 or any(field_id(i) != i for i in ids):
        raise ValueError("Need exactly 830 distinct official string IDs")
    ordered = sorted(ids)
    random.Random(42).shuffle(ordered)
    splits = {
        "learn": sorted(ordered[:100]),
        "validation": sorted(ordered[100:200]),
        "evaluation": sorted(ordered[200:]),
    }
    if len(set().union(*(set(s) for s in splits.values()))) != sum(
        map(len, splits.values())
    ):
        raise ValueError("Overlapping splits")
    return splits


def resolve(rows, keys):
    """Same unit and identical source row can collapse. Conflicting copies stay unknown."""
    grouped = defaultdict(list)
    for row in rows:
        if any(row.get(k) is None for k in keys):
            continue
        grouped[tuple(row[k] for k in keys)].append(row)
    values, identical, conflicts = {}, 0, 0
    for key, group in grouped.items():
        distinct = {x["row_sha256"] for x in group}
        identical += len(group) - len(distinct)
        if len(distinct) > 1:
            conflicts += 1
        values[key] = group[0]["abbreviation"] if len(distinct) == 1 else "UNKNOWN"
    return values, identical, conflicts


def normalize_file(path, kind, method, model):
    obj = read(path)
    if kind == "experience" and method == "hiexp":
        if not isinstance(obj, dict) or set(obj) != {"e1", "e2"}:
            raise ValueError("Unexpected HiExp wrapper")
        groups = list(obj.items())
    else:
        groups = [("", obj)]
    rows = []
    raw_counts, field_sets, reasons, rollout = Counter(), set(), Counter(), Counter()
    for level_key, group in groups:
        if not isinstance(group, list):
            raise ValueError("Expected a JSON array")
        for index, raw in enumerate(group):
            fields = tuple(sorted(raw))
            field_sets.add(fields)
            raw_counts[str(raw.get("abbreviation"))] += 1
            reasons[reason_status(raw)] += 1
            record = dict(
                model=model,
                method=method,
                source_path=path.relative_to(ART).as_posix(),
                source_row=f"/{level_key}/{index}" if level_key else f"/{index}",
                source_fields=fields,
                row_sha256=sha(canonical(raw)),
                raw_abbreviation=raw.get("abbreviation"),
                abbreviation=label(raw),
                reason_if_present=raw.get("reason"),
                error_if_present=raw.get("error"),
            )
            if kind == "trajectory":
                record.update(
                    query_id=field_id(raw.get("query_id")), r_idx=raw.get("r_idx")
                )
                rollout[str(raw.get("r_idx"))] += 1
            else:
                if level_key and str(raw.get("level")) != level_key[1:]:
                    raise ValueError("Inconsistent hierarchy level")
                record.update(
                    entry_id=field_id(raw.get("id" if level_key else "bullet_id")),
                    level=level_key,
                    stage_or_section=raw.get("section"),
                    entry_text_if_present=raw.get("bullet_text", raw.get("title")),
                )
            rows.append(record)
    keys = ["query_id"] if kind == "trajectory" else ["level", "entry_id"]
    units, duplicates, conflicts = resolve(rows, keys)
    summary = read(path.with_name("summary.json"))
    total_field = (
        "n_failed"
        if kind == "trajectory"
        else ("n_total" if method == "hiexp" else "n_bullets")
    )
    summary_match = (
        dict(raw_counts) == summary["counts"] and len(rows) == summary[total_field]
    )
    stats = dict(
        kind=kind,
        model=model,
        method=method,
        rows=len(rows),
        units=len(units),
        invalid_id_rows=sum(any(r.get(k) is None for k in keys) for r in rows),
        identical_duplicates=duplicates,
        conflicting_units=conflicts,
        field_sets=sorted(field_sets),
        valid_six_family_units=sum(x in FAMILIES for x in units.values()),
        unclassified_units=sum(x == "UNKNOWN" for x in units.values()),
        nonempty_error_fields=sum(bool(r["error_if_present"]) for r in rows),
        raw_label_counts=dict(raw_counts),
        reason_field_status=dict(reasons),
        rollout_indices=dict(rollout),
        files=2,
        summary_total=summary[total_field],
        summary_counts=summary["counts"],
        summary_matches=summary_match,
    )
    return rows, units, stats


def scan():
    configs, stats, exp_groups, files = {}, {}, {}, []
    buffers = {"trajectory": [], "experience": []}
    for kind, methods in (("trajectory", METHODS), ("experience", METHODS[1:])):
        for model in MODELS:
            for method in methods:
                path = (
                    ART
                    / "taxonomy"
                    / f"BCP_{kind}_failure"
                    / method
                    / model
                    / "details.json"
                )
                rows, units, info = normalize_file(path, kind, method, model)
                if kind == "trajectory":
                    configs[model, method] = {k[0]: v for k, v in units.items()}
                    stats[model, method] = info
                else:
                    exp_groups[model, method] = units
                buffers[kind].extend(rows)
                files.append(info)
    for kind, rows in buffers.items():
        jsonl(NORM / f"{kind}_labels.jsonl", rows)
    return configs, stats, exp_groups, files, buffers


def assess(model, method, configs, info, universe, paper):
    i = METHODS.index(method)
    current = configs[model, method]
    base = configs[model, "vanilla"]
    observed = len(current)
    correct_fig1 = paper["figure1_correct"][model][i]
    table_rate = paper["table1"][model][i]
    n = len(universe) if universe is not None else None
    gap = n - observed - correct_fig1 if n is not None else None
    comp = (100 * (n - observed) / n) if n else None
    paired = [len(base.keys() - current.keys()), len(current.keys() - base.keys())]
    fig3 = paper["figure3b_fixed_regressed_vs_vanilla"][model].get(method)
    verified = bool(
        n
        and not (current.keys() - universe)
        and info["summary_matches"]
        and not info["invalid_id_rows"]
        and not info["conflicting_units"]
        and info["units"] == observed
        and set(info["rollout_indices"]) == {"0"}
        and gap == 0
        and round(comp, 2) == table_rate
        and (fig3 is None or paired == fig3)
    )
    return dict(
        model=model,
        method=method,
        listed_failures=observed,
        fig1_correct=correct_fig1,
        published_accuracy_pct=table_rate,
        universe=n,
        outside_universe=len(current.keys() - universe) if n is not None else None,
        fig1_partition_gap=gap,
        unlisted_share_pct=round(comp, 6) if comp is not None else None,
        unlisted_minus_table1_pp=round(comp - table_rate, 6)
        if comp is not None
        else None,
        observed_vanilla_only_and_method_only=paired if method != "vanilla" else None,
        fig3_fixed_regressed=fig3,
        complement_verified=verified,
    )


def schema(infos):
    return {
        "source_format": "UTF-8 JSON. Source row positions are zero-based JSON pointers.",
        "fields_by_schema": {
            f"{kind}/{method}": sorted(
                {
                    tuple(s)
                    for x in infos
                    if x["kind"] == kind and x["method"] == method
                    for s in x["field_sets"]
                }
            )
            for kind, methods in (("trajectory", METHODS), ("experience", METHODS[1:]))
            for method in methods
        },
        "id_rule": "String conversion preserves leading zeros. Empty, missing, Boolean or composite IDs are invalid.",
        "trajectory_unit": ["model", "method", "query_id"],
        "experience_unit": [
            "model",
            "method",
            "level (empty for flat lists)",
            "entry_id (bullet_id or id)",
        ],
        "stage": "ACE/FINDER section preserved. HiExp e1/e2 arrays are checked against the row level; title is a title, not a trajectory description.",
        "fields_kept_private": [
            "source_path",
            "source_row",
            "source_fields",
            "row_sha256",
            "reason_if_present",
            "error_if_present",
            "entry_text_if_present",
            "raw_abbreviation",
            "query_id",
        ],
        "row_hash": "SHA-256 of UTF-8 canonical JSON (sorted keys, no whitespace, ensure_ascii=False); original file SHA-256 in lock.",
        "missing": "A failed trajectory remains failed for missing family, annotation error, or conflicting copies; normalized UNKNOWN. Raw ERROR separately tallied. Unrecognized non-error codes retained.",
        "verification": "A missing or disputed configuration has no imputed correct results. The fourth backbone has playbooks only.",
        "original_paths": "Relative source paths plus JSON pointers locate every private row. run_file is a path and error is annotation diagnostics; neither is a behavioral reason.",
    }


def sample_order(ids, model, seed=20261202, method="finder"):
    return sorted(ids, key=lambda q: (sha(f"{seed}|{model}|{method}|{q}".encode()), q))


def sample_strata(candidates, model, primary_families, additional):
    """Use predeclared strata only when row-level behavioral reasons are available."""
    used, picked = set(), []
    strata = [
        (f"primary/{f}", [q for q, v in candidates.items() if v == f], 10)
        for f in primary_families
    ]
    for name, ids, limit in [*strata, *additional]:
        batch = sample_order(set(ids) - used, model)[:limit]
        picked.extend((name, q) for q in batch)
        used.update(batch)
    return picked
