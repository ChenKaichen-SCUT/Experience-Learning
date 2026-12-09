"""Use the pinned native ReAct step verbatim with one hook just before the environment call."""
import ast
import inspect
import re
import textwrap
from common6 import *
def extract(source,name,owner=None):
    tree=ast.parse(source);pool=tree.body
    if owner:pool=next(n.body for n in pool if isinstance(n,ast.ClassDef) and n.name==owner)
    n=next(v for v in pool if isinstance(v,ast.FunctionDef) and v.name==name)
    return ast.unparse(n)
def witness():
    import upstream as off
    files={"react":("agent/react.py","step","ReactAgent"),"world":("envs/alfworld/alfworld.py","step","AlfworldEnv"),"parser":("prompts/alfworld.py","LLM_PARSER",None)}
    src={};hashes={}
    for k,(path,n,owner) in files.items():
        b=off.source(path);hashes[path]=sha(b);src[k]=extract(b.decode("utf8"),n,owner)
    path=ZERO.parent/"evaluate.py";src["dispatch"]=extract(path.read_text(encoding="utf8"),"alfworld_run","World")
    return dict(sources=src,pinned_upstream_sha256=hashes,baseline_dispatch_file=fh(path))
def canon_function(w):
    base=ast.parse("def spelling(action): pass").body[0];world=ast.parse(w["sources"]["world"]).body[0];adapter=ast.parse(w["sources"]["dispatch"]).body[0]
    assert isinstance(world.body[0],ast.If) and [x.targets[0].id for x in adapter.body[:2]]==["alias","dispatched"]
    base.body=[world.body[0],*adapter.body[:2],ast.parse("return action, dispatched").body[0]]
    scope={"re":re};exec(compile(ast.fix_missing_locations(ast.Module(body=[base],type_ignores=[])),"<native action spelling>","exec"),scope)
    return scope["spelling"]
def step_function(w):
    import upstream as off
    tree=ast.parse(w["sources"]["react"]);f=tree.body[0]
    indexes=[i for i,n in enumerate(f.body) if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and ast.unparse(n.value.func)=="self.env.step"]
    assert len(indexes)==1
    f.body.insert(indexes[0],ast.parse("others['action'] = self.review_before_dispatch(others['action'], message_type)").body[0])
    scope=dict(off.scope);exec(compile(ast.fix_missing_locations(tree),"<frozen ReAct with pre-dispatch review>","exec"),scope);return scope["step"]
def portable_parser(w):
    import __future__
    class Msg:
        def __init__(self,content):self.content=content
    scope={"re":re,"AIMessage":Msg,"HumanMessage":Msg}
    exec(compile(w["sources"]["parser"],"<pinned LLM_PARSER>","exec",flags=__future__.annotations.compiler_flag),scope)
    return scope["LLM_PARSER"]
if __name__=="__main__":locked(OUT/"native_adapter_witness.json",witness())
