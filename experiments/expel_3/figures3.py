"""Scientific figures from the published per-seed summaries, no outcome-dependent smoothing."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter,ScalarFormatter
from io3 import OUT,csvrows,get

COLORS=["#20577A","#BB562F","#40775A"]


def figures():
    raw=csvrows(OUT/"efficiency_summary.csv")
    data={(r["split"],r["slot"],r["policy"],r["depth"],float(r["fraction"])):r for r in raw if r["scope"]=="all"}
    m=get(OUT/"metrics_summary.json")["studies"]
    fractions=[.1,.25,.5,1.]
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False,"axes.titlelocation":"left"})
    for slot in ("1","2"):
        suffix="" if slot=="1" else "_slot2"
        for cost in (False,True):
            fig,axes=plt.subplots(2,2,figsize=(11.4,7.2),sharey=True,layout="constrained")
            for i,split in enumerate("AB"):
                for j,ax in enumerate(axes[i]):
                    baseline=m[split]["all"][slot]["arms"]["G0"]["rate"]
                    ax.axhline(baseline,color="#626971",lw=1.2,ls="--",label="Static control")
                    if cost:
                        name=("G3R","G4R")[j]
                        configs=[(name,d,k) for d,k in zip(("one","two","all"),("One content","Two contents","All conditions"),strict=True)]
                        title=("Global feedback","Context-weighted feedback")[j]+" with abstention"
                    else:
                        configs=[(p+("F","R")[j],"all",lab) for p,lab in (("G3","Global feedback"),("G4","Context-weighted"))]
                        title=("One history required","Abstention allowed")[j]
                    for a,(policy,d,label) in enumerate(configs):
                        records=[data[split,slot,policy,d,f] for f in fractions]
                        xs=[float(r["distinct_attempts_mean"]) if cost else 100*f for f,r in zip(fractions,records,strict=True)]
                        ys=[float(r["success_rate_mean"]) for r in records]
                        es=[float(r["success_rate_sd"]) for r in records]
                        ax.errorbar(xs,ys,yerr=es,marker=("o","s","^")[a],ms=5,capsize=3,elinewidth=1.,lw=1.7,
                                    alpha=.92,color=COLORS[a],label=label)
                    ax.set_title(f"{split}   {title}",weight="bold",fontsize=11)
                    ax.grid(axis="y",alpha=.18)
                    ax.set_axisbelow(True)
                    ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
                    if i==1:
                        ax.set_xlabel("Distinct historical attempts (log scale)" if cost else "Learning games sampled (%)")
                    if j==0:
                        ax.set_ylabel(("Test valid_seen (128)" if split=="A" else "Test valid_unseen (134)")+"\nTask success")
                    if cost:
                        ax.set_xscale("log")
                        ax.set_xticks([25,50,100,250,500,1000])
                        ax.xaxis.set_major_formatter(ScalarFormatter())
                        ax.tick_params(axis="x",which="minor",bottom=False)
                    else:
                        ax.set_xticks([10,25,50,100])
                    if i==0 and j==(0 if cost else 1):
                        ax.legend(loc="lower right",fontsize=8,ncol=2,framealpha=.94)
            for ax in axes.flatten():
                ax.set_ylim(.405,.715)
            fig.suptitle(("Collection cost and held-out success" if cost else "Learning-set size and held-out success")+f"   |   Fixed history slot {slot}\n"+
                ("Each line spans 10%, 25%, 50% and 100% of learning games. Counts include static controls." if cost else
                 "All available history conditions for sampled learning games.")+" Bars show ±1 SD over eight fixed seeds.",fontsize=12,weight="medium")
            path=OUT/(("feedback_collection_cost" if cost else "feedback_efficiency")+suffix+".png")
            fig.savefig(path,dpi=150)
            plt.close(fig)


if __name__=="__main__":
    figures()
