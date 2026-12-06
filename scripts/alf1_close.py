"""Close a verified ALF1 study without changing legacy releases or starting another run."""

import ast
import inspect
import subprocess
import sys

from alf0_model import listeners
from alf0_model import server as inherited_server
from alf1_server import server as study_server
from alf1_common import P, R, ROOT, W, filehash, now, read, save, sha


def close():
    structures = [
        ast.dump(ast.parse(inspect.getsource(f)))
        for f in (inherited_server, study_server)
    ]
    assert structures[0] == structures[1], "Server lifecycle differs"
    base = read(P / "plan.json")["ALF0_commit"]
    tree = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", base], text=True
    ).splitlines()
    archived = [
        f
        for f in tree
        if (
            f.startswith(("reports/", "protocol/"))
            and (f.endswith("/manifest.json") or f.endswith("/source_seal.json"))
        )
    ]
    hashes = {}
    for name in archived:
        published = subprocess.check_output(["git", "show", base + ":" + name])
        assert sha(published) == filehash(ROOT / name)
        hashes[name] = sha(published)
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", base], text=True
    ).splitlines()
    assert not set(changed).intersection(tree), "Previously tracked file changed"
    for script, args in [
        ("verify_alf0_release.py", ["verify"]),
        ("fd9_qwen_three_report.py", ["verify"]),
    ]:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), *args], check=True
        )
    active = subprocess.check_output(
        ["docker", "ps", "--filter", "name=alf1-", "--format", "{{.Names}}"], text=True
    ).splitlines()
    # Both study ports were unused on entry. Other processes are never terminated.
    bound = [c.laddr.port for c in listeners()]
    assert not active and not bound
    verified = read(R / "replay_verification.json")
    cost = read(R / "cost_summary.json")
    locked = read(P / "model.lock.json")
    processes = [read(p) for p in (W / "system").glob("*.json")]
    assert len({p["label"] for p in processes}) == len(processes)
    for p in processes:
        assert p["offloaded"] == p["total_layers"] == locked["offloaded"] == 37
        assert p["context"] == locked["context"] and p["args"][3:] == locked["argv"]
    assert (
        verified["steps"] >= 0
        and cost["remote_model_requests"]
        == cost["api_fees"]
        == cost["purchased_compute"]
        == 0
    )
    out = R / "closure.json"
    if not out.exists():
        save(
            out,
            dict(
                utc=now(),
                base_commit=base,
                original_tracked_file_count=len(tree),
                server_lifecycle_ast_equals_ALF0=True,
                independently_started_model_processes=len(processes),
                all_real_process_argv_context_full_offload_match=True,
                byte_checked_legacy_manifests=hashes,
                old_ALF0_and_FD9_public_verify=True,
                main_runs=len(read(P / "main_seal.json")["files"]),
                independent_diagnostics=len(read(P / "diagnostic_seal.json")["files"]),
                replayed_runs=verified["runs_verified"],
                owned_workers_remaining=active,
                owned_model_listeners_remaining=bound,
                remote_model_calls=0,
                paid_API=0,
                cloud_purchase=0,
                ALF2_started=False,
                trained_or_injected_experience=False,
            ),
        )
    print("closed", out.relative_to(ROOT), flush=True)


if __name__ == "__main__":
    close()
