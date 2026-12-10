"""Paired game outcomes with pre-existing opening clusters retained."""
from common11 import *
from html import escape
def build():
    rs=csvrows(OUT/"task_comparison.csv");groups={}
    for r in rs:groups.setdefault(r["opening_sha256"],[]).append(r)
    palette={(0,1):("#086a53","#ffffff"),(1,0):("#a73d32","#ffffff"),(1,1):("#c5dfd1","#18382f"),(0,0):("#e6e8e9","#35414a")}
    pieces=['<svg xmlns="http://www.w3.org/2000/svg" width="850" height="452" viewBox="0 0 850 452" role="img" aria-labelledby="title desc"><title id="title">32 paired game outcomes in eight opening groups</title><desc id="desc">Each labeled cell represents one preregistered game. B-only wins and A-only wins are shown separately.</desc><rect width="100%" height="100%" fill="#fcfbf8"/><g font-family="Segoe UI,Arial,sans-serif" fill="#22333b">']
    def txt(x,y,s,size=14,anchor="start",color="#22333b",bold=False):pieces.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" font-size="{size}" font-weight="{650 if bold else 400}">{escape(str(s))}</text>')
    txt(20,31,"Which games changed outcome?",23,bold=True);txt(20,55,"One cell per game, grouped by its original visible room description.")
    for i,(pair,label) in enumerate([((0,1),"B only"),((1,0),"A only"),((1,1),"Both solved"),((0,0),"Neither solved")]):
        x=22+147*i;pieces.append(f'<rect x="{x}" y="71" width="19" height="16" rx="3" fill="{palette[pair][0]}"/>');txt(x+25,84,label)
    txt(20,115,"Opening");txt(798,115,"Net B − A",anchor="middle")
    for i,(h,gg) in enumerate(sorted(groups.items())):
        y=127+35*i;txt(20,y+19,h[:8],13);net=0
        for j,r in enumerate(gg):
            a,b=int(r["A_won"]),int(r["B_won"]);net+=b-a;x=106+j*59;c,tc=palette[a,b]
            pieces.append(f'<rect x="{x}" y="{y}" width="54" height="26" rx="4" fill="{c}"/>');txt(x+27,y+18,r["t"],13,"middle",tc,True)
        txt(798,y+19,("+" if net>0 else "")+str(net),15,"middle",bold=True)
    txt(20,431,"A = native static P1. B = adaptive risk intervention. Success comes from the environment's terminal receipt.",13)
    pieces.append("</g></svg>");raw(OUT/"paired_outcomes.svg",("\n".join(pieces)+"\n").encode())
if __name__=="__main__":build()
