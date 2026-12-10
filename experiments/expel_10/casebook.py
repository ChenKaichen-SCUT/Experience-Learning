"""Post hoc examples chosen by fixed identity hashes within transparent outcome categories."""
from collections import defaultdict
from common10 import *
def build():
    specs={s["pair_id"]:s for s in unz(OUT/"controlled_prefix_packets.json.gz")};rs=csvrows(OUT/"controlled_comparison.csv");candidates=defaultdict(list)
    for r in rs:
        e,p=[r[k+"_won"]=="True" for k in "EP"]
        label="P_rescue" if p and not e else "P_harm" if e and not p else "both_failed" if not(e or p) else "P_shorter" if int(r["P_remaining"])<int(r["E_remaining"]) else "E_shorter" if int(r["E_remaining"])<int(r["P_remaining"]) else "equal_success_length"
        candidates[r["policy"],label].append(r)
    book=[]
    for (policy,label),lst in sorted(candidates.items()):
        r=min(lst,key=lambda r:tag([42,policy,label,r["game_id"],r["pair_id"]]))
        s=specs[r["pair_id"]];res=dict(policy=policy,category=label,t=r["t"],game_id=r["game_id"],state=s["before"],pair_id=r["pair_id"],joint_choice=r["joint_choice"],branches={})
        for a in "EP":
            f=OUT/"controlled_raw"/policy/(r["t"]+"-"+a+".json.gz");ep=unz(f);n=ep["forced_index"];fs=ep["trajectory"][n]
            res["branches"][a]=dict(prediction=ep["prediction"],actual_feedback=fs["actor_feedback"],immediate_raw_feedback=fs["environment"]["observation"],no_effect=ep["actual_no_effect_label"],
                post_D=ep["after_forced"]["D_hat"],won=ep["terminal_success"],remaining=ep["remaining_successful_path_length"],stop=ep["termination_reason"],subsequent_commands=[v["dispatched"] for v in ep["trajectory"][n+1:]],raw=rel(f),sha256=fh(f))
        book.append(res)
    jl(OUT/"controlled_cases.jsonl",book)
if __name__=="__main__":build()

