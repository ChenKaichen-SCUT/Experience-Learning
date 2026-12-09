"""Open outcomes only after every main and sparse-feedback prediction has been frozen."""
from collections import defaultdict
from statistics import mean

from io3 import OUT, ROOT, TWO, csvout, csvrows, get, jl, tag, ungz
from predict import check_freeze

COST=("env_steps","calls","requests_attempted","input_tokens","output_tokens","refused_input_tokens","seconds")
MODES=("1","2","joint")
POLICIES=("G0","G1","G2","G2E","G3F","G3R","G4F","G4R","FULL")
STUDIES=("A","B","CV_U","CV_V","cross262","cv262")


def targets_for(split):
    return [split,"cross262"] if split in ("A","B") else ["CV_"+split[0],"cv262"]


class Truth:
    def __init__(self):
        self.v=get(OUT/"visible_tasks.json")
        self.f=jl(OUT/"experience_feedback.jsonl")
        self.fid={x["feedback_id"]:x for x in self.f}
        self.fi={(x["target"],x["content_id"],x["slot"]):x for x in self.f}
        self.ep={e["execution_id"]:e for e in jl(TWO/"intervention_episodes.jsonl")}
        self.base={b["target_task_id"]:b["SS"] for b in get(TWO/"intervention_manifest.json")["phase_b"]}
        self.full={}
        native_files={}
        for r in jl(TWO/"experience_target_catalog.jsonl"):
            t=r["target_task_id"]
            # FULL is the native, published E3-P1 receipt even if some exact prompts coincide.
            e=dict(r["arms"]["E3-P1"])
            if e["path"] not in native_files:
                native_files[e["path"]]=[(x["task_id"],len(x.get("refused_requests",[])),
                    sum(z["receipt"]["input_tokens"] for z in x.get("refused_requests",[]))) for x in jl(ROOT/e["path"])]
            native_t,n_refused,refused_tokens=native_files[e["path"]][e["line"]-1]
            assert native_t==t
            e.update(requests_attempted=e["calls"]+n_refused,refused_input_tokens=refused_tokens)
            self.full[t]=e,any(z["source_game_id"] is not None for z in r["dynamic"])
            b=self.ep[self.base[t]]
            assert b["success"]==r["arms"]["E2-P1"]["success"] and all(b[k]==r["arms"]["E2-P1"][k] for k in ("calls","env_steps","input_tokens","output_tokens"))
        for e in self.ep.values():
            e.update(requests_attempted=e["calls"],refused_input_tokens=0)
        for r in csvrows(TWO/"transfer_matrix.csv"):
            e=self.ep[r["intervention_id"]]
            e.update(requests_attempted=int(r["model_requests_attempted"]),refused_input_tokens=int(r["refused_input_tokens"]))
            b=self.ep[r["baseline_id"]]
            b.update(requests_attempted=int(r["baseline_requests_attempted"]),refused_input_tokens=int(r["baseline_refused_input_tokens"]))
        # Static controls outside the historical candidate matrix can also exhaust native context.
        import gzip
        import json
        exhausted_files={}
        for e in self.ep.values():
            if e["termination_reason"]=="native_context_exhausted":
                path=ROOT/e["path"]
                if path not in exhausted_files:
                    opener=gzip.open if path.suffix==".gz" else open
                    with opener(path,"rt",encoding="utf8") as stream:
                        exhausted_files[path]=[json.loads(line) for line in stream]
                receipt=exhausted_files[path][e["line"]-1]
                if e["origin"]=="new":
                    receipt=receipt["episode"]
                refused=receipt.get("refused_requests",[])
                assert tag(receipt)==e["episode_sha256"]
                e.update(requests_attempted=e["calls"]+len(refused),refused_input_tokens=sum(r["receipt"]["input_tokens"] for r in refused))

    def execution(self,t,h,s):
        return self.fi[t,h,s]["intervention"]["execution_id"] if h else self.base[t]

    def actual(self,t,h,s):
        return self.ep[self.execution(t,h,s)]

    def main_rows(self,pred):
        rows=[]
        for p in pred:
            t,mode=p["t"],p["mode"]
            v=self.v[t]
            base=self.actual(t,None,None)
            values=list(p["actions"].items())
            if mode=="joint":
                values.append(("G0",[None,None,"static"]))
            else:
                values.append(("G2E",[None,None,"uniform_expectation"]))
            values.append(("FULL",[None,None,"published"]))
            for policy,(h,s,reason) in values:
                ed=None
                if policy=="FULL":
                    e,use=self.full[t]
                    win=int(e["success"])
                    cost={k:e[k] for k in COST}
                    locator=e["path"]+"#L"+str(e["line"])
                elif policy=="G2E":
                    choices=[self.actual(t,a["content"],int(mode)) for a in v["candidates"]] or [base]
                    win=mean(int(e["success"]) for e in choices)
                    use=bool(v["candidates"])
                    cost={k:mean(e[k] for e in choices) for k in COST}
                    locator=""
                else:
                    ed=self.execution(t,h,s)
                    e=self.ep[ed]
                    win=int(e["success"])
                    use=h is not None
                    cost={k:e[k] for k in COST}
                    locator=e["path"]+"#L"+str(e["line"])
                rows.append(dict(split=p["split"],target=t,game_id=v["game_id"],visible_sha256=v["visible_sha256"],mode=mode,
                    policy=policy,eligible=int(bool(v["candidates"])),candidates=len(v["candidates"]),selected_content=h or "",
                    selected_slot=s or "",action_reason=reason,used=int(use),refused=int(reason in ("nonpositive","unsupported")),
                    unsupported_fallback=int(reason in ("unsupported","unknown_g1")),baseline_success=int(base["success"]),success=win,delta=win-int(base["success"]),
                    execution_id=ed or "",receipt=locator,**cost))
        return rows

    def oracle(self,ts,mode):
        fixed=(1,2) if mode=="joint" else (int(mode),)
        forced=optional=0
        for t in ts:
            b=int(self.actual(t,None,None)["success"])
            ys=[int(self.actual(t,h["content"],s)["success"]) for h in self.v[t]["candidates"] for s in fixed]
            best=max(ys,default=b)
            forced+=best
            optional+=max(best,b)
        return dict(n=len(ts),forced_wins=forced,static_allowed_wins=optional,posthoc_only=True)


def main_bundles(main=None):
    main=jl(OUT/"selection_predictions.jsonl") if main is None else main
    grouped=defaultdict(list)
    for r in main:
        q=r.copy()
        del q["split"]
        grouped[r["split"]].append(q)
    support=ungz(OUT/"prediction_support.json.gz")
    return {k:dict(**support[k],predictions=grouped[k]) for k in support}


def bundles():
    index=ungz(OUT/"training_samples.json.gz")
    main=main_bundles()
    for key,plan in index["plans"].items():
        bundle=main[plan["split"]] if plan["main"] else ungz(OUT/"efficiency_predictions"/(key+".json.gz"))
        assert tag(bundle)==plan["prediction_sha256"]
        yield key,plan,bundle


def evaluate():
    check_freeze()
    truth=Truth()
    out=truth.main_rows(jl(OUT/"selection_predictions.jsonl"))
    csvout(OUT/"offline_task_comparison.csv",out)
    return truth,out


if __name__=="__main__":
    evaluate()
