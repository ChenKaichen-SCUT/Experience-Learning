"""Seal verified files and byte-range offsets after stopping FD2 downloads; no network."""

import hashlib
from collections import defaultdict

from common import canonical, dump, read, sha
from fd2_control import FD, PROTO, REPORT
from fd2_download import BLOCK, dest, verified_path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory():
    lock = read(PROTO / "sources.lock.json")
    files = []
    totals = defaultdict(
        lambda: {
            "expected_bytes": 0,
            "received_bytes": 0,
            "verified_files": 0,
            "files": 0,
        }
    )
    ranges = {}
    for item in lock["files"] + [lock["runtime_wheel"]]:
        file = dest(item)
        key = item["group"] + "/" + item["relative"]
        check = verified_path(item)
        verified = False
        pieces = []
        if check.exists():
            receipt = read(check)
            actual = digest(file)
            if actual != receipt["sha256"] or (
                item["sha256"] and actual != item["sha256"]
            ):
                raise ValueError("Completed file failed digest verification: " + key)
            if not item["sha256"]:
                with file.open("rb") as stream:
                    blob = hashlib.sha1(
                        b"blob " + str(item["bytes"]).encode() + b"\0" + stream.read()
                    ).hexdigest()
                if blob != item["git_blob"]:
                    raise ValueError("Git blob mismatch: " + key)
            received = file.stat().st_size
            if received != item["bytes"]:
                raise ValueError("Completed file size mismatch")
            verified = True
        else:
            if file.exists():
                raise ValueError("Unverified assembled file: " + key)
            for part in sorted(file.parent.glob(file.name + ".range*")):
                offset = int(part.name.rsplit(".range", 1)[1])
                length = part.stat().st_size
                if offset % BLOCK or length > min(BLOCK, item["bytes"] - offset):
                    raise ValueError("Out-of-bounds saved range")
                pieces.append(
                    {"offset": offset, "length": length, "sha256": digest(part)}
                )
            received = sum(p["length"] for p in pieces)
            ranges[key] = pieces
        group = "encoder_weights" if key.endswith(".safetensors") else item["group"]
        t = totals[group]
        t["files"] += 1
        t["verified_files"] += int(verified)
        t["expected_bytes"] += item["bytes"]
        t["received_bytes"] += received
        files.append(
            {
                "resource": key,
                "expected_bytes": item["bytes"],
                "received_bytes": received,
                "complete_verified": verified,
                "verified_sha256": actual if verified else None,
                "verified_utc": receipt["verified_utc"] if verified else None,
                "partial_ranges": len(pieces),
                "range_manifest_sha256": sha(canonical(pieces)) if pieces else None,
            }
        )
    dump(FD / "system/private_range_hashes.json", ranges)
    completions = [
        read(FD / n)["finished_utc"]
        for n in ("download_status.json", "runtime_download_status.json")
        if (FD / n).exists()
    ]
    dump(
        REPORT / "download_inventory.json",
        {
            "files": files,
            "totals": dict(totals),
            "last_transfer_check_utc": max(completions, default=None),
            "range_digest_method": "SHA256 of canonical UTF-8 JSON list of offsets, lengths and SHA256; private detailed receipt retained. Only whole-file upstream matches count as verified.",
            "bandwidth_sample": {
                k: v
                for k, v in read(FD / "system/bandwidth.json").items()
                if k != "current_files"
            },
        },
    )
    print(
        "Verified files and hashed partial ranges",
        {k: (v["received_bytes"], v["expected_bytes"]) for k, v in totals.items()},
    )


if __name__ == "__main__":
    inventory()
