"""Recheck the actual execution image, local retriever, account admission and live provider format."""

import asyncio
import json
import subprocess
from fd6_sandbox import FLAGS, IMAGE, execute
from fd6_runner import search_schema
from fd7_control import account, call, payload, session
from fd7_paths import FD, immutable, read, utc
from fd7_search import calibrate


def sandbox():
    code = """import os,socket,pathlib,json
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
try: s.connect(('192.0.2.1',9)); route=True
except OSError: route=False
print(json.dumps(dict(uid=os.getuid(),external_route=route,root_read_only=bool(os.statvfs('/').f_flag & os.ST_RDONLY),no_capabilities='CapEff:\\t0000000000000000' in pathlib.Path('/proc/self/status').read_text(),secret_present=any(x.endswith(('API_KEY','TOKEN','PASSWORD')) for x in os.environ),host_mount_present=any(pathlib.Path(x).exists() for x in ['/workspace/api.txt','/var/run/docker.sock']))))"""
    observed = json.loads(
        subprocess.check_output([*FLAGS, "python", "-I", "-S", "-c", code], text=True)
    )
    assert observed == dict(
        uid=65534,
        external_route=False,
        root_read_only=True,
        no_capabilities=True,
        secret_present=False,
        host_mount_present=False,
    )
    f = "def run(args,get_seen_document):\n    return get_seen_document(args['id'])"
    yes = execute(f, {"id": "fixture"}, {"fixture"}, {"fixture": "public test"}.get)
    no = execute(f, {"id": "not-seen"}, {"fixture"}, {"fixture": "public test"}.get)
    assert (
        yes["result"] == "public test"
        and no["accesses"]
        and not no["accesses"][0]["allowed"]
        and "error" in no
    )
    immutable(
        FD / "system/sandbox.json",
        {
            "platform": observed,
            "image": IMAGE,
            "seen_read": True,
            "unseen_denied": True,
            "host_mounts": 0,
        },
    )


def provider():
    if (FD / "system/format.json").exists():
        return
    assert read(FD / "system/replay_complete.json")["before_any_model_generation"]
    with session() as s:
        assert account(s)
    q = [
        {
            "role": "user",
            "content": "In a synthetic fixture, call search to look up a fictional museum founding year. Use a tool first.",
        }
    ]
    first = call(
        "preflight-1", "format", payload(q, [search_schema()]), phase="preflight"
    )
    msg = {
        k: v
        for k, v in first["choices"][0]["message"].items()
        if k in ("role", "content", "reasoning_content", "tool_calls")
    }
    calls = msg["tool_calls"]
    assert calls and all(c["function"]["name"] == "search" for c in calls)
    q.extend(
        [
            msg,
            *[
                {
                    "role": "tool",
                    "tool_call_id": c["id"],
                    "content": "Synthetic interface test only. The year is 1987.",
                }
                for c in calls
            ],
            {
                "role": "user",
                "content": "Return a JSON object with the year as a number in the year field.",
            },
        ]
    )
    last = call("preflight-2", "format", payload(q, json_mode=True), phase="preflight")
    assert json.loads(last["choices"][0]["message"]["content"])["year"] == 1987
    immutable(
        FD / "system/format.json",
        {
            "model": last["model"],
            "fingerprint": last["system_fingerprint"],
            "json_mode": True,
            "roundtrip": True,
            "provider_max_output": 393216,
            "utc": utc(),
        },
    )


def run():
    sandbox()
    asyncio.run(calibrate())
    provider()


if __name__ == "__main__":
    run()
