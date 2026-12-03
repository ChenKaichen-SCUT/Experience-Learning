"""Build all numerical FD0 reports offline from the locked evidence."""

import argparse
import subprocess
from collections import Counter

from common import (
    ART,
    CODE,
    FAMILIES,
    LOCAL,
    METHODS,
    MODELS,
    NORM,
    PROTO,
    REPORT,
    canonical,
    dump,
    jsonl,
    read,
    sha,
    table,
)
from coverage import coverage, inventory_playbooks
from normalize import assess, make_split, scan, schema
from pairs import export, paired_examples


def check_lock():
    lock = read(PROTO / "sources.lock.json")
    commit = subprocess.check_output(
        ["git", "-C", str(CODE), "rev-parse", "HEAD"], text=True
    ).strip()
    if (
        commit != lock["code"]["commit"]
        or subprocess.check_output(
            ["git", "-C", str(CODE), "status", "--porcelain", "--untracked-files=no"]
        ).strip()
    ):
        raise ValueError("Need a clean upstream checkout at the locked revision")
    for file in lock["artifacts"]["files"]:
        if sha((ART / file["path"]).read_bytes()) != file["sha256"]:
            raise ValueError("Locked upstream file differs: " + file["path"])
    return lock


def failure_counts(configs, audit, n, destination=REPORT):
    out = []
    for (model, method), failures in configs.items():
        counts = Counter(failures.values())
        families = [
            *FAMILIES,
            "UNKNOWN",
            *sorted(counts.keys() - set(FAMILIES) - {"UNKNOWN"}),
        ]
        for family in families:
            x = counts[family]
            out.append(
                dict(
                    model=model,
                    method=method,
                    family=family,
                    listed_n=x,
                    listed_failures=len(failures),
                    universe=n,
                    listed_incidence_pct=round(100 * x / n, 4) if n else None,
                    failure_composition_pct=round(100 * x / len(failures), 4),
                    complement_verified=audit[model, method]["complement_verified"],
                )
            )
    table(destination / "failure_counts.csv", out[0].keys(), out)


def figure_comparisons(configs, paper, n):
    out = []
    if n:
        for model in MODELS:
            vanilla = Counter(configs[model, "vanilla"].values())
            for i, method in enumerate(METHODS):
                freqs = Counter(configs[model, method].values())
                fig1 = paper["figure1_visible"][model][i]
                for family, published in fig1.items():
                    measured = freqs[family]
                    out.append(
                        dict(
                            model=model,
                            method=method,
                            source="Fig1_printed_family_count",
                            family=family,
                            published=published,
                            computed=measured,
                            difference=measured - published,
                        )
                    )
                if method == "vanilla":
                    continue
                for family, published in zip(
                    FAMILIES, paper["figure3a_reductions_pp"][model][method]
                ):
                    measured = round(100 * (vanilla[family] - freqs[family]) / n, 1)
                    out.append(
                        dict(
                            model=model,
                            method=method,
                            source="Fig3a_reduction_pp_rounded_1dp",
                            family=family,
                            published=published,
                            computed=measured,
                            difference=round(measured - published, 1),
                        )
                    )
    table(
        REPORT / "figure_checks.csv",
        ["model", "method", "source", "family", "published", "computed", "difference"],
        out,
    )
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--without-ids",
        action="store_true",
        help="Write label-set-only outputs under .local/partial_fd0",
    )
    args = p.parse_args()
    lock = check_lock()
    paper = read(PROTO / "paper_checks.json")
    has_ids = (LOCAL / "official_ids.json").is_file() and not args.without_ids
    splits = make_split(read(LOCAL / "official_ids.json")) if has_ids else None
    hashes = (
        {k: {"n": len(v), "sha256": sha(canonical(v))} for k, v in splits.items()}
        if splits
        else None
    )
    if splits:
        if (
            sha(canonical(read(LOCAL / "official_ids.json")))
            != lock["question_ids"]["combined_ids_sha256"]
        ):
            raise ValueError("ID input differs from locked column projection")
        dump(NORM / "split_ids.json", splits)
    universe = set(splits["evaluation"]) if splits else None
    configs, stats, exp_labels, infos, buffers = scan()
    audit = {
        (m, a): assess(m, a, configs, info, universe, paper)
        for (m, a), info in stats.items()
    }
    checks = list(audit.values())
    if universe is None:
        partial = LOCAL / "partial_fd0"
        failure_counts(configs, audit, None, partial)
        export(configs, audit, None, partial)
        dump(
            partial / "inventory.json",
            {
                "status": "label_sets_only_no_verified_universe",
                "configurations": checks,
            },
        )
        print(
            "ID universe unavailable. Label-set comparisons saved under .local/partial_fd0."
        )
        return
    table(REPORT / "config_checks.csv", checks[0].keys(), checks)
    failures = sum(len(v) for v in configs.values())
    exp_total = sum(len(v) for v in exp_labels.values())
    counts = {k: len(v) for k, v in buffers.items()}
    manual, entries = inventory_playbooks(buffers, exp_labels, paper)
    n = len(universe) if universe is not None else None
    failure_counts(configs, audit, n)
    figs = figure_comparisons(configs, paper, n)
    pair_rows, _, profile = export(configs, audit, universe)
    paired_examples(configs, audit, universe, buffers)
    coverage(exp_labels, configs, entries)
    readable = sum(
        x["reason_field_status"].get("nonempty_text", 0)
        for x in infos
        if x["kind"] == "trajectory"
    )
    if readable:
        raise RuntimeError(
            "Behavioral text is present: apply the frozen qualitative-review protocol before publishing."
        )
    jsonl(REPORT / "reason_review.redacted.jsonl", [])
    reasons = []
    for info in infos:
        if info["kind"] == "trajectory":
            reasons.append(
                dict(
                    model=info["model"],
                    method=info["method"],
                    failed_rows=info["rows"],
                    rows_without_reason=info["rows"],
                    eligible_for_behavior_review=0,
                    primary_sample=0,
                    supplement_sample=0,
                    crosscheck_sample=0,
                    behavior_count=None,
                    prevalence=None,
                    status="not_estimable_no_trajectory_reason",
                )
            )
    table(REPORT / "subtype_counts.csv", reasons[0].keys(), reasons)
    dump(PROTO / "schema_mapping.json", schema(infos))
    inventory = dict(
        artifacts_files=len(lock["artifacts"]["files"]),
        raw_rows=dict(counts),
        card_expected={"trajectory": 4451, "experience": 747},
        independent_units_within_configs={
            "trajectory": failures,
            "experience": exp_total,
        },
        split_fingerprints=hashes,
        split_hash_format="SHA256(canonical JSON array of lexicographically sorted string IDs)",
        labels=infos,
        accuracy_checks=checks,
        learned_manuals=manual,
        label_groups_without_trajectory_taxonomy=["qwen35_9b"],
        experience_reason_nonempty=sum(
            x["reason_field_status"].get("nonempty_text", 0)
            for x in infos
            if x["kind"] == "experience"
        ),
        trajectory_reason_eligible=readable,
        figure_differences=[r for r in figs if r["difference"]],
        schema_version=1,
    )
    dump(REPORT / "inventory.json", inventory)
    if universe:
        import narrative_tables
        from charts import render

        narrative_tables.render(inventory, profile)
        render(configs, pair_rows)
    print(
        "Rows:",
        dict(counts),
        "verified complements:",
        sum(x["complement_verified"] for x in checks),
        "of",
        len(checks),
        "; behavior-reviewable:",
        readable,
    )


if __name__ == "__main__":
    main()
