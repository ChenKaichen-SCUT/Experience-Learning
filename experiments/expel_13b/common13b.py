"""Bind the inherited execution modules to a separate, explicitly frozen study configuration."""
import os
import sys
from pathlib import Path

STUDY = Path(__file__).resolve().parent
PARENT = STUDY.parent / "expel_13"
REPO = STUDY.parents[1]
PARENT_REVISION = "30cace04b793fe45fe8be70e8728ddb2d1588d7d"
INDEX_SHA = "5923844d00d851158cc3e24fd38457de438ea1cacb4126a63e33982f8d142244"
os.environ["EXPEL13_OUT"] = str(STUDY / "outputs")
os.environ["EXPEL13_WORK"] = str(REPO / ".local/expel13b")
sys.path.insert(1,str(PARENT))
import common13 as original
from common13 import *
OLD = PARENT / "outputs"
assert OUT == STUDY / "outputs" and WORK == REPO / ".local/expel13b"

def design():
    return get(STUDY / "design.json")

def original_environment():
    env = os.environ.copy()
    env["EXPEL13_OUT"] = str(OLD)
    env["EXPEL13_WORK"] = str(WORK / "parent_replay")
    return env

def old_verification():
    args = [sys.executable, "-E", "-u", str(PARENT / "verify13.py"), "--pre-release"]
    result = subprocess.check_output(args, cwd=ROOT, env=original_environment())
    return json.loads(result.decode().strip().splitlines()[-1])
