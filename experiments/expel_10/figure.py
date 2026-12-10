"""One row per independent game. The length shown excludes the forced action."""
from common10 import *
from html import escape
def build():
    pairs=csvrows(OUT/"controlled_comparison.csv");cells=[];w=810;h=151+len(pairs)//2*27
    def text(x,y,s,style="",anchor="start"):cells.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" {style}>{escape(str(s))}</text>')
    cells.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc"><title id="title">Controlled outcomes across two continuation policies</title><desc id="desc">Sixteen games. Each successful branch shows its real remaining actions. A cross denotes failure.</desc><rect width="100%" height="100%" fill="#fbfaf6"/><g font-family="Segoe UI,Arial,sans-serif" fill="#1e2c35">')
    text(20,30,"Controlled outcomes on the same 16 games",'font-weight="650" font-size="22"');text(20,52,"Green cells show a win and its remaining actions. A cross marks an unsuccessful continuation.",'font-size="14"')
    columns=[45,148,242,335,433,516,625,706]
    for x,s in zip(columns,["Game","Static P1","Prefix","Arbiter","π1 · E","π1 · P","π2 · E","π2 · P"]):text(x,87,s,'font-weight="650" font-size="14"',"middle")
    for i,(a,b) in enumerate(zip(pairs[::2],pairs[1::2],strict=True)):
        y=101+i*27
        if i%2==0:cells.append(f'<rect x="10" y="{y-1}" width="762" height="25" rx="3" fill="#f0efea"/>')
        for x,s in zip(columns[:4],[a["t"],"won" if a["static_win"]=="True" else "failed",a["depth"],a["joint_choice"]]):text(x,y+16,s,'font-size="14"',"middle")
        for x,(q,k) in zip(columns[4:],[(a,"E"),(a,"P"),(b,"E"),(b,"P")]):
            win=q[k+"_won"]=="True";color="#c2e4d6" if win else "#e7e9ea"
            cells.append(f'<rect x="{x-28}" y="{y}" width="56" height="23" rx="4" fill="{color}"/>');text(x,y+16,q[k+"_remaining"] if win else "×",'font-weight="600" font-size="14"',"middle")
    text(20,h-17,"π1 uses the original learned P1 rules. π2 uses the same frozen actor and demonstrations without P1 rules.",'font-size="13"')
    cells.append("</g></svg>");raw(OUT/"controlled_outcomes.svg",("\n".join(cells)+"\n").encode())
if __name__=="__main__":build()

