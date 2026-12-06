"""Online installation only. Retrieve the three checked official archives; never send model requests."""

import ast
import os
import shutil
import stat
import subprocess
import time
import zipfile
from pathlib import PurePosixPath

import requests
from alf0_common import COMMIT, W, P, filehash, now, save

KEYS = ("JSON_FILES_URL", "PDDL_FILES_URL", "TW_PDDL_FILES_URL")


def prepare(proxy=None):
    src = W / "upstream"
    assert (
        subprocess.check_output(
            ["git", "-C", str(src), "rev-parse", "HEAD"], text=True
        ).strip()
        == COMMIT
    )
    script = src / "scripts/alfworld-download"
    urls = {}
    for node in ast.parse(script.read_text(encoding="utf8")).body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in KEYS
        ):
            urls[node.targets[0].id] = ast.literal_eval(node.value)
    data = W / "data"
    arc = W / "archives"
    data.mkdir(parents=True, exist_ok=True)
    arc.mkdir(exist_ok=True)
    ledger = []
    inventory = []
    with requests.Session() as s:
        s.trust_env = False
        if proxy:
            s.proxies = {"https": proxy}
        for key in KEYS:
            url = urls[key]
            assert url.startswith(
                "https://github.com/alfworld/alfworld/releases/download/"
            )
            tag, name = url.split("/")[-2:]
            release = s.get(
                "https://api.github.com/repos/alfworld/alfworld/releases/tags/" + tag,
                timeout=45,
            )
            release.raise_for_status()
            asset = next(i for i in release.json()["assets"] if i["name"] == name)
            dest = arc / name
            if not dest.exists():
                part = dest.with_suffix(".part")
                last = None
                for attempt in range(4):
                    try:
                        offset = part.stat().st_size if part.exists() else 0
                        if offset != asset["size"]:
                            with s.get(
                                url,
                                headers={"Range": f"bytes={offset}-"} if offset else {},
                                stream=True,
                                timeout=(45, 180),
                            ) as resp:
                                resp.raise_for_status()
                                append = (
                                    offset
                                    and resp.status_code == 206
                                    and resp.headers.get(
                                        "Content-Range", ""
                                    ).startswith(f"bytes {offset}-")
                                )
                                if resp.status_code == 206 and offset and not append:
                                    raise ValueError("Unmatched partial download")
                                with part.open("ab" if append else "wb") as out:
                                    for block in resp.iter_content(1024 * 1024):
                                        out.write(block)
                        assert part.stat().st_size == asset["size"]
                        with zipfile.ZipFile(part) as z:
                            assert z.testzip() is None
                        os.replace(part, dest)
                        break
                    except (
                        requests.RequestException,
                        AssertionError,
                        ValueError,
                    ) as err:
                        last = err
                        time.sleep(1 + attempt)
                if not dest.exists():
                    raise RuntimeError("Official archive pending: " + name) from last
            h = filehash(dest)
            assert dest.stat().st_size == asset["size"] and asset.get("digest") in (
                None,
                "sha256:" + h,
            )
            with zipfile.ZipFile(dest) as z:
                for i in z.infolist():
                    rel = PurePosixPath(i.filename)
                    if (
                        rel.is_absolute()
                        or ".." in rel.parts
                        or "\\" in i.filename
                        or ":" in i.filename
                        or stat.S_ISLNK(i.external_attr >> 16)
                    ):
                        raise ValueError("Unsafe archive member")
                    target = data.joinpath(*rel.parts)
                    if i.is_dir():
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    # Upstream extraction retains existing files in archive order.
                    if not target.exists():
                        tmp = target.with_suffix(target.suffix + ".part")
                        with z.open(i) as fin, tmp.open("wb") as out:
                            shutil.copyfileobj(fin, out)
                        os.replace(tmp, target)
                    inventory.append([name, i.filename, i.file_size, i.CRC])
            ledger.append(
                dict(
                    url=url,
                    bytes=dest.stat().st_size,
                    sha256=h,
                    upstream_digest=asset.get("digest"),
                    members=len(z.infolist()),
                )
            )
            print(name, "verified", flush=True)
    logic = data / "logic"
    logic.mkdir(exist_ok=True)
    for n in ("alfred.pddl", "alfred.twl2"):
        shutil.copyfile(src / "alfworld/data" / n, logic / n)
    save(W / "install/archive-inventory.json", inventory)
    save(
        P / "data.lock.json",
        dict(
            upstream_commit=COMMIT,
            archives=ledger,
            inventory_sha256=filehash(W / "install/archive-inventory.json"),
            download_script_sha256=filehash(script),
            logic={p.name: filehash(p) for p in sorted(logic.iterdir())},
        ),
    )
    if not (W / "install/ready.json").exists():
        save(W / "install/ready.json", {"utc": now()})


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--https-proxy")
    prepare(parser.parse_args().https_proxy)
