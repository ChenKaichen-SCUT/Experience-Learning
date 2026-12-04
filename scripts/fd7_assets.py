"""Publish tested generic program bytes, with separate deployment and rejected-candidate manifests."""

from common import dump
from fd6_assets import retainable_text
from fd7_paths import ARMS, FD, P, R, ROOT, digest, read, sha
from fd7_replay import reference


def export_bytes(key, ident, asset, source):
    files = {}
    dest = ROOT / "assets/fd7" / key

    def save_text(p, t):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(t.encode("utf8"))
        files[p.relative_to(ROOT).as_posix()] = sha(p.read_bytes())

    if ident:
        draft = read(FD / "learning" / (ident + ".proposal.json"))["changes"]
        retainable_text(asset, source)
        for n, t in enumerate(asset["experience"], 1):
            assert t == draft["experience"].strip()
            save_text(dest / f"experience-{n}.md", t)
        if asset["edits"]:
            assert asset["edits"] == draft["edits"]
            p = dest / "edits.json"
            dump(p, asset["edits"])
            files[p.relative_to(ROOT).as_posix()] = sha(p.read_bytes())
        for name, tool in asset["tools"].items():
            assert any(
                t["name"] == name and t["code"] == tool["code"] for t in draft["tools"]
            )
            save_text(dest / (name + ".py"), tool["code"])
            p = dest / (name + ".schema.json")
            dump(
                p,
                {k: tool[k] for k in ("name", "description", "parameters")},
            )
            files[p.relative_to(ROOT).as_posix()] = sha(p.read_bytes())
        if asset["workflow"]:
            code = asset["workflow"]["code"]
            assert code == draft["workflow"]["code"]
            save_text(ROOT / "patches/fd7" / key / "routing.py", code)
    return files


def publish():
    freeze = read(P / "asset_freeze.json")
    result = {}
    for source, repeats in (("F04", 3), ("T07", 1)):
        for arm in ARMS:
            for repeat in range(1, repeats + 1):
                key = f"{source}-{arm}{repeat}"
                record = read(FD / "frozen" / (key + ".json"))
                assert digest(record) == freeze["cold_start_records"][key]
                asset = record["assets"]
                files = export_bytes(key, record["accepted"], asset, source)
                result[key] = {
                    "source": source,
                    "arm": arm,
                    "repeat": repeat,
                    "deployed": bool(repeat == 1 and record["accepted"]),
                    "accepted": record["accepted"],
                    "assets_sha256": digest(asset),
                    "tools": sorted(asset["tools"]),
                    "experience_entries": len(asset["experience"]),
                    "workflow": bool(asset["workflow"]),
                    "files": files,
                }
    # Keep executed but rejected model programs reproducible without promoting them to deployments.
    tested = {}
    retained = {v["accepted"]: v for v in result.values() if v["accepted"]}
    for p in sorted((FD / "learning").glob("*.outcome.json")):
        row = read(p)
        ident = row["id"]
        test = read(FD / "learning" / (ident + ".tests.json"))
        if ident in retained:
            files = retained[ident]["files"]
        elif test["validation_error"]:
            files = {}
        else:
            files = export_bytes(
                "tested_candidates/" + ident, ident, test["asset"], row["case"]
            )
        tested[ident] = {
            "source": row["case"],
            "arm": row["arm"],
            "repeat": row["repeat"],
            "slot": row["slot"],
            "accepted": row["accepted"],
            "validation_pass": test["validation_error"] is None,
            "proposal_sha256": row["proposal_sha256"],
            "applied_asset_sha256": row["asset_sha256"]
            if not test["validation_error"]
            else None,
            "files": files,
        }
    dump(ROOT / "assets/fd7/tested_manifest.json", tested)
    w = reference()
    wp = ROOT / "patches/fd7/human_reference/routing.py"
    wp.parent.mkdir(parents=True, exist_ok=True)
    wp.write_bytes(w["code"].encode())
    result["HW"] = {
        "authorship": "independent human feasibility reference",
        "provided_to_learner": False,
        "files": {wp.relative_to(ROOT).as_posix(): sha(wp.read_bytes())},
    }
    dump(R / "asset_manifest.json", result)
    dump(
        ROOT / "patches/fd7/manifest.json",
        {
            "freeze_sha256": sha((P / "asset_freeze.json").read_bytes()),
            "workflow_assets": {
                k: v["files"] for k, v in result.items() if k == "HW" or v["workflow"]
            },
        },
    )
    return result
