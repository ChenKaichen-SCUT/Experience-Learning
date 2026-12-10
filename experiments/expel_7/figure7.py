"""A deterministic SVG showing the two main metrics on their own scales."""
from html import escape
from common7 import *
def render():
    d=get(OUT/"metrics_summary.json");left=d["splits"]["UV_N"]["methods"];right=d["candidates"]["UV_N"]["methods"];names=["M0","M1","M2"];colors=["#536579","#237a78","#204ea2"]
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="325" viewBox="0 0 900 325" role="img" aria-labelledby="t desc">','<title id="t">N 组离线验证的两个主要指标</title><desc id="desc">各游戏权重相同，误差线表示游戏级百分位区间。左图 Brier 分数越低越好，右图同状态动作排序一致率越高越好。</desc>','<rect width="900" height="325" rx="10" fill="#f7f9fc"/>','<g font-family="Arial, Microsoft YaHei, sans-serif" fill="#192a40">']
    def text(x,y,s,size=14,anchor="start",bold=False,color="#192a40"):
        parts.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(str(s))}</text>')
    def line(x1,y1,x2,y2,color,width=1,dash=None):
        parts.append(f'<line x1="{x1:.2f}" x2="{x2:.2f}" y1="{y1:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{width}"'+(f' stroke-dasharray="{dash}"' if dash else '')+'/>')
    text(27,36,"N 组 · 游戏等权的离线验证",22,bold=True)
    for off,title,vals,axis,fmt in [(0,"无效果概率误差 · 越低越好",{k:left[k]["game_equal"]["brier"] for k in names},None,lambda v:f"{v:.2f}"),(450,"同状态动作排序 · 越高越好",{k:right[k]["effect"]["game_equal"] for k in names},(0,1),lambda v:f"{v:.0%}")]:
        text(off+27,79,title,17,bold=True)
        if axis is None:
            import math
            high=max([left["frequency"]["game_equal"]["brier"]["mean"]]+[v["ci95"][1] for v in vals.values()]);axis=(0, max(.05,math.ceil(high/.04)*.04))
        lo,hi=axis;start=off+74;end=off+423;x=lambda t:start+(end-start)*(t-lo)/(hi-lo)
        for i in range(5):
            val=lo+(hi-lo)*i/4;line(x(val),109,x(val),233,"#d9e0e9");text(x(val),257,fmt(val),13,"middle")
        if off:
            for v,col in ((.5,"#737e8b"),(.6,"#a06b21")):line(x(v),104,x(v),232,col,1.4,"4 4")
            text(off+26,289,"灰虚线 50% 随机排序    ·    棕虚线 60% 推进门槛",12,color="#526478")
        else:
            base=left["frequency"]["game_equal"]["brier"]["mean"];line(x(base),104,x(base),232,"#737e8b",1.4,"4 4");text(26,289,"灰虚线为训练频率参照",12,color="#526478")
        for j,k in enumerate(names):
            y=133+38*j;z=vals[k];text(off+26,y+5,k,15,bold=True);a,b=z["ci95"]
            if a is None:continue
            l,r=x(a),x(b);col=colors[j];line(l,y,r,y,col,3);line(l,y-6,l,y+6,col,2);line(r,y-6,r,y+6,col,2)
            parts.append(f'<circle cx="{x(z["mean"]):.2f}" cy="{y}" r="5.2" fill="{col}" />')
    text(26,313,"点为观测值，线为游戏级 95% 区间。方法间差异须看正文的配对区间。",12,color="#526478");parts.append("</g></svg>");return "\n".join(parts)+"\n"
if __name__=="__main__":raw(OUT/"primary_metrics.svg",render().encode())
