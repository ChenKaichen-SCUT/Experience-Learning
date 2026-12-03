"""Disposable unprivileged Linux Python. Only the trusted broker can resolve a seen document."""

import ast
import json
import subprocess
import time

from common import sha
from fd6_paths import FD, immutable

IMAGE = "sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1"
MODULES = {
    "re",
    "math",
    "json",
    "collections",
    "statistics",
    "string",
    "unicodedata",
    "itertools",
    "bisect",
    "difflib",
    "heapq",
    "operator",
    "typing",
    "functools",
    "textwrap",
    "html",
    "decimal",
    "fractions",
    "datetime",
}
LIMIT = 524288
FLAGS = [
    "docker",
    "run",
    "--pull=never",
    "--rm",
    "-i",
    "--network=none",
    "--read-only",
    "--user=65534:65534",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=24",
    "--memory=256m",
    "--memory-swap=256m",
    "--cpus=1",
    "--ulimit",
    "nofile=64:64",
    "--log-driver=none",
    IMAGE,
]
WRAPPER = """
import json,sys,contextlib,io
inp=sys.stdin
out=sys.stdout
def emit(obj):
    s=json.dumps(obj,ensure_ascii=True,allow_nan=False)
    if len(s)>524288: raise ValueError('Output exceeds isolated worker IPC bound')
    out.write(s+'\\n');out.flush()
def get_seen_document(docid):
    emit({'get':docid})
    msg=json.loads(inp.readline())
    if 'error' in msg: raise ValueError(msg['error'])
    return msg['text']
try:
    inp0=json.loads(inp.readline())
    ns={'get_seen_document':get_seen_document}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(inp0['code'],'<candidate>','exec'),ns)
        result=ns['run'](inp0['args'],get_seen_document)
    emit({'result':result})
except BaseException as e:
    emit({'error':type(e).__name__+': '+str(e)[:300]})
"""


def check_source(code):
    if not isinstance(code, str) or len(code.encode()) > 131072:
        raise ValueError("Invalid candidate source")
    tree = ast.parse(code)
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        raise ValueError("Missing run(args, get_seen_document)")
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            names = (
                [a.name for a in n.names]
                if isinstance(n, ast.Import)
                else [n.module or ""]
            )
            if any(v.split(".")[0] not in MODULES for v in names) or getattr(
                n, "level", 0
            ):
                raise ValueError("Unsupported library")
        if isinstance(n, ast.Attribute) and n.attr.startswith("__"):
            type_label = (
                n.attr == "__name__"
                and isinstance(n.value, ast.Call)
                and isinstance(n.value.func, ast.Name)
                and n.value.func.id == "type"
                and len(n.value.args) == 1
                and not n.value.keywords
            )
            if not type_label:
                raise ValueError("Runtime internals unavailable")
        if isinstance(n, ast.Name) and n.id in {
            "open",
            "exec",
            "eval",
            "compile",
            "__import__",
            "globals",
            "locals",
            "input",
            "breakpoint",
        }:
            raise ValueError("Unsupported operation")
    return tree


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False) + "\n"


def execute(code, args, seen, getter):
    check_source(code)
    started = time.monotonic()
    # timeout bounds an untrusted process only. It never shortens a DeepSeek decision or task.
    p = subprocess.Popen(
        [*FLAGS, "timeout", "-k", "2", "45", "python", "-I", "-S", "-u", "-c", WRAPPER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="ascii",
        errors="strict",
        bufsize=1,
    )
    docs = {}
    accesses = []
    result = {}
    try:
        p.stdin.write(encode({"code": code, "args": args}))
        p.stdin.flush()
        while True:
            line = p.stdout.readline(LIMIT + 2)
            if not line or len(line) > LIMIT + 1:
                raise ValueError("Incomplete/oversized isolated response")
            msg = json.loads(line)
            if "get" not in msg:
                if set(msg) not in ({"result"}, {"error"}):
                    raise ValueError("Invalid worker frame")
                result = msg
                break
            did = msg["get"]
            ok = isinstance(did, str) and did in seen
            if ok:
                if did not in docs:
                    docs[did] = getter(did)
                answer = {"text": docs[did]}
            else:
                answer = {"error": "Document not visible to this task"}
            accesses.append(
                {
                    "id": did if isinstance(did, str) else None,
                    "allowed": ok,
                    "source_sha256": sha(docs[did].encode()) if ok else None,
                }
            )
            p.stdin.write(encode(answer))
            p.stdin.flush()
    finally:
        p.stdin.close()
        p.stdout.close()
        p.wait()
    spans = []

    def visit(v):
        if isinstance(v, str):
            for line in v.splitlines():
                line = line.strip()
                if len(line) < 12:
                    continue
                for did, doc in docs.items():
                    at = doc.find(line)
                    if at >= 0:
                        spans.append(
                            {
                                "doc": did,
                                "chars": [at, at + len(line)],
                                "sha256": sha(line.encode()),
                            }
                        )
        elif isinstance(v, dict):
            for x in v.values():
                visit(x)
        elif isinstance(v, list):
            for x in v:
                visit(x)

    visit(result.get("result"))
    return {
        **result,
        "accesses": accesses,
        "ranges": spans,
        "seconds": round(time.monotonic() - started, 4),
    }


def self_test():
    probe = """import os,socket,json,pathlib,errno
caps=pathlib.Path('/proc/self/status').read_text()
network=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
try:
    network.connect(('192.0.2.1',9)); route=True
except OSError: route=False
try:
    pathlib.Path('/fd6-write-probe').write_text('check'); root_writable=True
except OSError: root_writable=False
print(json.dumps(dict(uid=os.getuid(),external_route=route,root_writable=root_writable,empty_caps='CapEff:\\t0000000000000000' in caps,credentials=any(k.endswith(('API_KEY','PASSWORD','TOKEN')) for k in os.environ),host_visible=any(pathlib.Path(p).exists() for p in ['/workspace/api.txt','/mnt/e/Experience Learning/api.txt','/var/run/docker.sock']))))"""
    meta = json.loads(
        subprocess.check_output([*FLAGS, "python", "-I", "-S", "-c", probe], text=True)
    )
    assert meta == {
        "uid": 65534,
        "external_route": False,
        "root_writable": False,
        "empty_caps": True,
        "credentials": False,
        "host_visible": False,
    }
    code = "def run(args,get_seen_document):\n    return get_seen_document(args['key'])"
    sample = {"α": "Café • 測試"}
    visible = execute(code, {"key": "α"}, set(sample), sample.__getitem__)
    denied = execute(code, {"key": "not-seen"}, set(sample), sample.__getitem__)
    assert (
        visible["result"] == sample["α"]
        and not denied["accesses"][0]["allowed"]
        and "error" in denied
    )
    return immutable(
        FD / "system/sandbox.json",
        {
            "image": IMAGE,
            "platform": meta,
            "unicode": True,
            "unseen_denied": True,
            "host_mounts": 0,
            "network_mode": "none",
            "functional_worker": True,
        },
    )
