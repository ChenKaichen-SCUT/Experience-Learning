"""Static scientific figure generated only from sealed evaluation estimates."""
from common8 import *

def draw():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D
    plt.rcParams.update({"svg.hashsalt":"expel8","font.family":"DejaVu Sans","font.size":10,
                         "axes.spines.top":False,"axes.spines.right":False})
    d=get(OUT/"metrics_summary.json")["directions"]["UV_N"]["ranking"]
    colors={"E":"#556579","V":"#3365a5","J":"#087d66"}
    fig,(a,b)=plt.subplots(1,2,figsize=(12,5.7),gridspec_kw={"width_ratios":[1,1.12]})
    fig.subplots_adjust(left=.14,right=.975,bottom=.24,top=.74,wspace=.41)
    fig.text(.045,.92,"Can historical outcomes rank executed alternatives?",size=19,weight="bold",color="#152b3b")
    fig.text(.045,.856,"ExpeL-8    /    U and V to N    /    Same game, reset and verified decision prefix",color="#506273",size=11)
    groups=[("all_unequal","All eligible\n172 pairs"),("same_immediate","Same feedback type\n100 pairs"),
            ("different_immediate","Different types\n72 pairs")]
    def point(ax,y,q,c):
        mid=q["mean"]*100; lo,hi=(v*100 for v in q["ci95"])
        ax.errorbar(mid,y,xerr=[[mid-lo],[hi-mid]],fmt="o",color=c,capsize=3,ms=5.5,lw=1.6)
    for i,(k,label) in enumerate(groups):
        y=2-i
        for dy,m in zip((.21,0,-.21),METHODS):
            point(a,y+dy,d[k]["methods"][m]["game_equal"],colors[m])
        for dy,diff,c in ((.18,"J-E",colors["J"]),(0,"V-E",colors["V"]),(-.18,"J-V","#93547a")):
            point(b,y+dy,d[k]["deltas"][diff],c)
    for ax,xv,limits,title,xlabel in ((a,50,(30,90),"A   Ranking agreement","Agreement (%)"),
                (b,0,(-42,42),"B   Within-game differences","Difference (percentage points)")):
        ax.axvline(xv,color="#8c939d",lw=1,ls="--",zorder=0);ax.set_xlim(*limits);ax.set_ylim(-.62,2.58)
        ax.set_title(title,loc="left",fontsize=13,weight="bold",pad=12);ax.set_xlabel(xlabel,labelpad=8)
        ax.spines["left"].set_visible(False);ax.spines["bottom"].set_color("#a8b0b9")
        ax.tick_params(axis="y",length=0,pad=7);ax.grid(axis="x",color="#e5e9ed",lw=.6)
        ax.set_axisbelow(True)
    a.set_yticks([2,1,0],[q[1] for q in groups]);b.set_yticks([2,1,0],["All","Same","Different"])
    def legend(ax,labels,cs):
        ax.legend([Line2D([0],[0],marker="o",color=c,lw=1.4) for c in cs],labels,ncol=3,loc="upper center",
                  bbox_to_anchor=(.5,-.23),frameon=False,handlelength=1.3,columnspacing=1.2,fontsize=9)
    legend(a,["E  Effect","V  Value","J  Joint"],list(colors.values()))
    legend(b,["J minus E","V minus E","J minus V"],[colors["J"],colors["V"],"#93547a"])
    fig.text(.045,.035,"Points give each eligible game equal weight. Bars show paired 95% game-bootstrap intervals. Raw pair counts are not game weights.",size=9,color="#506273")
    target=OUT/"primary_ranking.svg"
    fig.savefig(target,metadata={"Date":None})
    raw(target,("\n".join(line.rstrip() for line in target.read_text(encoding="utf8").splitlines())+"\n").encode())
    plt.close(fig)
if __name__=="__main__":draw()
