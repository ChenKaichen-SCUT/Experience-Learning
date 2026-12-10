"""Independent portable references from historical static P1 requests and pinned native code."""
import ast
from common11 import *
def create():
    mf=get(OUT/"new_game_manifest.json");families={g["task_type"] for g in mf["games"]};olds=get(E[4]/"independent_test_manifest.json")["games"]
    table={(r["t"],r["arm"]):r["receipt_file"] for r in csvrows(E[4]/"task_comparison.csv")};out={}
    for family in sorted(families):
        g=min((g for g in olds if g["task_type"]==family),key=lambda g:g["task_id"])
        p=E[4]/table[g["task_id"],"B1"];obj=unz(p);ep=obj.get("episode",obj);rq=ep["model_calls"][0]["request"];msg=rq["messages"][0]["content"]
        assert msg.endswith(g["official_task"]) and msg.count(g["official_task"])==1
        out[family]=dict(source=rel(p),source_file_sha256=fh(p),game=g["task_id"],source_initial_task=g["official_task"],instruction_prefix=msg[:-len(g["official_task"])],request_config={k:v for k,v in rq.items() if k!="messages"})
    wit=get(E[6]/"native_adapter_witness.json");f="envs/alfworld/alfworld.py"
    src=subprocess.check_output(["git","-C",str(ROOT/".local/expel0/upstream"),"show","e41ec9a24823e7b560c561ab191441b56d9bcefc:"+f]);assert sha(src)==wit["pinned_upstream_sha256"][f]
    node=next(x for x in ast.parse(src).body if isinstance(x,ast.FunctionDef) and x.name=="process_observation")
    locked(OUT/"native_replay_reference.json",dict(static=out,process_observation=ast.unparse(node),source_sha256=sha(src),native_witness=fh(E[6]/"native_adapter_witness.json")))
if __name__=="__main__":create()
