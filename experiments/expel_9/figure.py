"""Scientific summary from sealed metrics; no smoothing, projections or new experimental groups."""
from common9 import *
def draw():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D
    plt.rcParams.update({"svg.hashsalt":"expel9","font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False})
    d=get(OUT/"metrics_summary.json")["directions"]["UV_N"];a=d["state"]["ranking"];b=d["progress"]["ranking"]
    fig,(ax,bx)=plt.subplots(1,2,figsize=(12.8,5.65))
    fig.subplots_adjust(left=.14,right=.98,bottom=.24,top=.72,wspace=.63)
    fig.text(.035,.915,"Learning from witnessed paths to task completion",size=19,weight="bold",color="#163048")
    fig.text(.035,.85,"ExpeL-9    /    U and V to N    /    Shorter documented success continuation ranks higher",size=11,color="#526675")
    colors={"depth":"#748599","D_hat":"#28739b","E":"#687788","J":"#986136","P":"#08785e"}
    def panel(ax,table,groups,methods,labels,title):
        n=len(methods)
        for i,(k,label) in enumerate(groups):
            y=len(groups)-i-1
            for j,m in enumerate(methods):
                q=table[k]["methods"][m]["game_equal"]
                if q["mean"] is None:continue
                mid=q["mean"]*100;lo,hi=[x*100 for x in q["ci95"]]
                ax.errorbar(mid,y+(.18*((n-1)/2-j)),xerr=[[mid-lo],[hi-mid]],fmt="o",color=colors[m],ms=5.5,lw=1.6,capsize=3)
        ax.set_title(title,loc="left",size=13,weight="bold",pad=11);ax.set_xlim(0,100);ax.set_ylim(-.55,len(groups)-.40)
        ax.set_yticks(list(range(len(groups)))[::-1],[f"{v}\n{table[k]['pairs']:,} pairs" for k,v in groups])
        ax.axvline(50,ls="--",color="#878e96",lw=1,zorder=0);ax.grid(axis="x",color="#e3e7eb",lw=.8);ax.set_axisbelow(True)
        ax.spines["left"].set_visible(False);ax.spines["bottom"].set_color("#aebac4");ax.tick_params(axis="y",length=0,pad=7)
        ax.set_xlabel("Game-equal agreement (%)",labelpad=8)
        ax.legend([Line2D([0],[0],color=colors[m],marker="o",lw=1.4) for m in methods],labels,ncol=n,loc="upper center",
                  bbox_to_anchor=(.5,-.24),frameon=False,handlelength=1.15,columnspacing=1.2,fontsize=9)
    panel(ax,a,[("same_depth_nonterminal","Same depth,\nnonterminal"),("siblings_nonterminal","Same parent,\nnonterminal")],
          ["depth","D_hat"],["Depth only","State distance"],"A   After observing the state")
    panel(bx,b,[("all","All eligible"),("both_other","Both other feedback"),("different","Different feedback types")],
          ["E","J","P"],["E  Effect","J  Value","P  Progress"],"B   Before executing an action")
    fig.text(.035,.025,"Bars show 95% game-bootstrap intervals. In N, no candidate pair has two distinct successful continuations on each side.",size=9,color="#526675")
    p=OUT/"progress_results.svg";fig.savefig(p,metadata={"Date":None});plt.close(fig)
    raw(p,("\n".join(line.rstrip() for line in p.read_text(encoding="utf8").splitlines())+"\n").encode())
if __name__=="__main__":draw()
