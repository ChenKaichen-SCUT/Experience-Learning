"""Paired outcomes for all registered games. Color and shape both encode the result."""
from xml.etree import ElementTree as ET
from common12 import *
def render():
    rows=csvrows(OUT/"task_comparison.csv");g=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",width="830",height="248",viewBox="0 0 830 248",role="img")
    def el(p,node,**a):return ET.SubElement(p,node,{k.replace("_","-"):str(v) for k,v in a.items()})
    def label(x,y,s,size=14,color="#172d38",bold=False):
        el(g,"text",x=x,y=y,fill=color,font_family="system-ui, sans-serif",font_weight="700" if bold else "400",font_size=size).text=s
    def symbol(x,y,code):
        if code==2:el(g,"rect",x=x-9,y=y-9,width=18,height=18,rx=3,fill="#225e8e")
        elif code==1:el(g,"polygon",points=f"{x},{y-11} {x+11},{y} {x},{y+11} {x-11},{y}",fill="#11745d")
        else:el(g,"circle",cx=x,cy=y,r=8,fill="#eef1f3",stroke="#83949d",stroke_width=2)
    el(g,"title").text="Paired terminal outcomes on 15 previously failed games"
    el(g,"desc").text="First high-risk decisions: G0 won one and G1 won four. Never-high-risk games: each won the same one. No G0-only wins."
    el(g,"rect",width=830,height=248,fill="#fff")
    label(22,30,"Paired terminal outcomes on 15 previously failed games",21,bold=True)
    label(22,57,"Both proposals start from the same observed history. Each symbol represents one game.",13)
    for group,y,title in [("first_high",102,"First high-risk decision"),("never_high",170,"No high-risk trigger")]:
        label(22,y+4,title,15,bold=True)
        for i,r in enumerate(q for q in rows if q["group"]==group):
            x=245+73*i;a=int(r["G0_won"]);b=int(r["G1_won"]);assert b>=a
            symbol(x,y,2 if a else b);label(x-16,y+26,r["t"],12)
    for x,c,s in [(30,1,"G1 only"),(185,2,"Both solved"),(365,0,"Neither solved")]:
        symbol(x,222,c);label(x+18,227,s,14)
    return ET.tostring(g,encoding="utf-8",xml_declaration=True)
if __name__=="__main__":raw(OUT/"paired_outcomes.svg",render())
