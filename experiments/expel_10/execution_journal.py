"""One environment attempt per condition. On process interruption restore only its sealed path."""
from common10 import *
class Journal:
    def __init__(self,w,g,folder):
        self.w=w;self.g=g;self.folder=folder;self.steps=[];self.live=False
        self.folder.mkdir(parents=True,exist_ok=True);self.log=folder/"physical.jsonl"
    def event(self,kind,**kv):append(self.log,dict(kind=kind,**kv))
    def reset(self,g):
        assert g==self.g and not self.steps
        p=self.folder/"reset.json"
        if not p.exists():
            v=self.w.reset(g);put(p,v);self.event("reset",purpose="start",sha256=tag(v));self.live=True
        self.initial=get(p);return self.initial
    def call(self,op,**kw):
        assert op=="step";n=len(self.steps)+1;cmd=kw["command"];p=self.folder/f"env-{n:02d}.json"
        if p.exists():
            old=get(p);assert old["command"]==cmd;v=old["reply"]
        else:
            if not self.live:
                init=self.w.reset(self.g);self.event("reset",purpose="technical_restore",sha256=tag(init));assert init==self.initial
                for i,(a,r) in enumerate(self.steps,1):
                    replay=self.w.call("step",command=a);self.event("technical_replay",step=i,command=a,sha256=tag(replay));assert replay==r
                self.live=True
            v=self.w.call("step",command=cmd);put(p,dict(command=cmd,reply=v))
            self.event("action",step=n,command=cmd,sha256=tag(v))
        self.steps.append((cmd,v));return v

