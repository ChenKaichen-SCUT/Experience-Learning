"""Keep controlled, historical and genuinely new-game evidence separate."""
from collections import Counter
from common10 import *
def main():
    rs=csvrows(OUT/"controlled_comparison.csv");cm=get(OUT/"controlled_summary.json");fm=get(OUT/"formal_summary.json")
    tables={}
    for pol in ("pi1","pi2"):
        groups={}
        for label,v in (("old_static_solved","True"),("old_static_failed","False")):
            g=[r for r in rs if r["policy"]==pol and r["static_win"]==v];assert len(g)==8
            groups[label]=dict(games=[r["t"] for r in g],**{k+"_wins":[r["t"] for r in g if r[k+"_won"]=="True"] for k in ("E","P","J")})
        tables[pol]=groups
    order={}
    for pol in ("pi1","pi2"):
        strict=[r for r in rs if r["policy"]==pol and r["E_won"]==r["P_won"]=="True" and r["E_remaining"]!=r["P_remaining"]]
        order[pol]=[dict(t=r["t"],shorter="P" if int(r["P_remaining"])<int(r["E_remaining"]) else "E",D_shorter="P" if float(r["P_D_hat"])<float(r["E_D_hat"]) else "E" if float(r["P_D_hat"])>float(r["E_D_hat"]) else "tie",E_remaining=int(r["E_remaining"]),P_remaining=int(r["P_remaining"])) for r in strict]
    mixed={r["t"] for r in rs if r["policy"]=="pi1" and r["E_won"]!=r["P_won"]}
    rescue={p:{r["t"] for r in rs if r["policy"]==p and r["E_won"]=="False" and r["P_won"]=="True"} for p in ("pi1","pi2")}
    harm={p:{r["t"] for r in rs if r["policy"]==p and r["E_won"]=="True" and r["P_won"]=="False"} for p in ("pi1","pi2")}
    hist=[r for r in csvrows(E[9]/"candidate_progress_comparison.csv") if r["split"]=="UV_N" and (float(r["A_E"])-float(r["B_E"]))*(float(r["A_P"])-float(r["B_P"]))<0]
    add=dict(static_strata=tables,strict_distance_comparisons=order,replicated_P_rescues=sorted(rescue["pi1"]&rescue["pi2"]),replicated_P_harms=sorted(harm["pi1"]&harm["pi2"]),
        opposite_win_direction=sorted((rescue["pi1"]&harm["pi2"])|(harm["pi1"]&rescue["pi2"])),
        historical_candidate_census=dict(strict_disagreements=len(hist),games=len({r["game_id"] for r in hist}),both_children_missing_success_distance=sum(not r["A_D"] and not r["B_D"] for r in hist)))
    put(OUT/"metrics_summary.json",dict(controlled=cm,formal=fm,diagnostics=add))
if __name__=="__main__":main()

