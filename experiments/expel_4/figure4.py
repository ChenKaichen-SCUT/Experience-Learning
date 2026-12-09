"""Plot registered, game-paired comparisons. Numeric 95% intervals remain in the report."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shared4 import OUT,get
def render():
    m=get(OUT/"metrics_summary.json")
    rows=[("D4F-D3F","Dynamic vs initial, both forced"),("D4F-D1","Dynamic vs source similarity, forced"),("D4F-D5","Dynamic vs random history, forced"),
          ("D4R-D4F","Allow refusal vs require history"),("D4R-Matched-R","Learned vs fixed random refusal (same rate)"),
          ("D4R-B1","Dynamic with refusal vs static P1"),("D4R-B2","Dynamic with refusal vs full ExpeL-P1")]
    fig,ax=plt.subplots(figsize=(9.2,4.7),layout="constrained")
    for i,(key,label) in enumerate(rows):
        r=m["paired"][key];lo,hi=r["game95_pp"];val=r["difference_pp"];c="#17647C" if i<3 else "#A9522E"
        ax.plot([lo,hi],[i,i],color=c,lw=2.1);ax.plot([lo,hi],[i,i],"|",color=c,ms=8);ax.scatter(val,i,color=c,s=37,zorder=4)
    ax.axvline(0,color="#444B50",ls="--",lw=1);ax.set_yticks(range(len(rows)),[s for _,s in rows]);ax.invert_yaxis()
    ax.set_xlabel("Difference in task success (percentage points)");ax.spines[["top","right","left"]].set_visible(False);ax.tick_params(axis="y",length=0)
    ax.grid(axis="x",alpha=.15);ax.set_title("Third-step selection on 128 new games",loc="left",fontweight="bold",pad=26,fontsize=14)
    ax.text(0,1.025,"Dots show paired differences. Lines show 95% game-bootstrap intervals.",transform=ax.transAxes,fontsize=10,color="#4E575C")
    fig.savefig(OUT/"formal_paired_comparisons.png",dpi=155);plt.close(fig)
if __name__=="__main__":render()
