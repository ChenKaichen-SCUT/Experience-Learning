"""Freeze matched diagnostic items, all possible learning inputs, actor and scoring before generation."""

import sys
from alf0_model import hermetic
from alf2r_common import (
    BASE,
    GUIDE,
    MIX,
    P,
    R,
    ROOT,
    W,
    W2,
    digest,
    exclusive,
    filehash,
    now,
    read,
    save,
    verify_files,
)
from alf2r_local import count, serving, turn_seed
from alf2r_diag import wire as diagnostic_wire, order, prepare as diagnostic_prepare
from alf2r_learn import ids, wire as learning_wire


def freeze():
    hermetic()
    if (P / "freeze.json").exists():
        verify_files(P / "freeze.json")
        return
    assert not any(
        (W / i).exists() for i in ("diagnostics", "proposals", "custodian", "episodes")
    )
    assert (P / "source_import.lock.json").exists()
    diagnostic_prepare()
    diagnostics = {}
    proposals = {}
    with serving("preflight-tokenizer"):
        for i in range(1, 7):
            label = f"D{i:02}"
            compact = any(
                count(diagnostic_wire(label, a)) + 1 >= 16384 for a in ("A", "B", "C")
            )
            for arm in "ABC":
                w = diagnostic_wire(label, arm, compact)
                length = count(w)
                assert length + 1 < 16384
                diagnostics[label + "-" + arm] = dict(
                    wire=digest(w),
                    tokens=length,
                    compact=compact,
                    seed=turn_seed("diag|" + label),
                )
        for arm in ("G", "L"):
            for c in ids(arm):
                proposals[c] = {}
                for rep in ("G",) if arm == "G" else ("B", "C"):
                    chosen = rep
                    compact = False
                    w = learning_wire(arm, c, chosen, compact)
                    length = count(w)
                    if length + 1 >= 16384:
                        compact = True
                        w = learning_wire(arm, c, chosen, True)
                        length = count(w)
                    if length + 1 >= 16384 and chosen == "B":
                        chosen = "C"
                        w = learning_wire(arm, c, chosen, True)
                        length = count(w)
                    proposals[c][rep] = dict(
                        wire=digest(w),
                        tokens=length,
                        compact=compact,
                        representation=chosen,
                        seed=turn_seed("proposal|" + c),
                    )
    save(P / "wire_plan.json", dict(diagnostics=diagnostics, proposals=proposals))
    save(
        P / "plan.json",
        dict(
            utc=now(),
            base=BASE,
            guide="docs/alf2_r/" + GUIDE,
            total_diagnostic=18,
            total_proposal=16,
            candidate_draws_per_slot=1,
            source_effects="natural histories only",
            new_official_split="train, ALF2 inherited, no Seen/Unseen",
            diagnostic_order=order(),
            semantic_examiner="Researcher with local receipt access; sees source outcomes and full preceding ordinary history, no holdout reset; may admit/reject unchanged fields only",
            code_score="Arm A JSON answer codes independently of validity of supports; B/C unique enumerated Q rows. Unparsed counted separately.",
            eligibility="L: at least one supported reusable rule from selected events from both outcomes; otherwise T only. G omitted only when no eligible general rule.",
            token_budget_per_asset=600,
            T_only_exception=1200,
            common_k_when_both_nonempty=True,
            planned_slots=72,
            actions=50,
            decisions=50,
            core="L-G and L-O, or T-O primarily and T-G exploratory",
            bootstrap_seed=120602,
            bootstrap=10000,
            probes="Only L with eligible registered discordance, earliest source R3/S3 in distinct floors; use ALF2 paired probe seeds, <=6 local actions",
            all_calls_local=True,
            real_heldout_reset_before_assets=False,
            new_consolidation_calls=0,
            model_judge_calls=0,
            remote_cost_authorization=0,
        ),
    )
    allpaths = [
        *P.rglob("*"),
        ROOT / "docs/alf2_r" / GUIDE,
        ROOT / "tests/test_recovery_alf2r.py",
        *ROOT.glob("scripts/alf2r_*.py"),
    ]
    old = read(ROOT / "protocol/alf2/freeze.json")["files"]
    allpaths.extend(ROOT / n for n in old)
    allpaths.extend(
        ROOT / "scripts" / (n + ".py")
        for n in (
            "alf2_common",
            "alf2_recovery",
            "alf2_scores",
            "alf2_prepare",
            "alf2_metrics",
            "alf2_analyze",
        )
    )
    save(
        P / "freeze.json",
        dict(
            utc=now(),
            files={
                p.relative_to(ROOT).as_posix(): filehash(p)
                for p in allpaths
                if p.is_file()
            },
            selected_sha256=filehash(W2 / "selected/selected.json"),
            key_files={
                f.stem: filehash(f) for f in (W / "diagnostic_keys").glob("*.json")
            },
            prompts_before_new_generations=True,
            stage_resets=0,
        ),
    )


if __name__ == "__main__":
    with exclusive():
        freeze()
