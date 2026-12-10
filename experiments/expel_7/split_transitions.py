"""Custodian; the feature packets have no outcomes. Identity comparisons never access scores."""
from common7 import *
DIRECTIONS={"UV_N":("UV","N"),"U_V":("U","V"),"V_U":("V","U")}
def build(rs,gi):
    packets={};labels={};plans={}
    for c in "UVN":
        subset=[r for r in rs if r["cohort"]==c];pk={}
        for r in subset:
            v=dict(input_id=r["input_id"],game_id=r["game_id"],before=r["before"],action=r["action"])
            assert pk.setdefault(v["input_id"],v)==v
        packets[c]=[pk[i] for i in sorted(pk)]
        labels[c]=[dict(transition_id=r["transition_id"],input_id=r["input_id"],game_id=r["game_id"],y=r["y_no_effect"],visible=r["after"]["visible_observation"]) for r in sorted(subset,key=lambda s:s["transition_id"])]
    for name,(a,b) in DIRECTIONS.items():
        test=sorted(g for g,z in gi.items() if z["cohort"]==b);train=[];excluded=[]
        for g,z in sorted(gi.items()):
            if z["cohort"] not in a:continue
            matches={f:[h for h in test if (g==h if f=="game_id" else gi[h][f]==z[f])] for f in ("game_id","initial_text_sha256","task_and_opening_sha256")}
            hits={k:v for k,v in matches.items() if v}
            if hits:excluded.append(dict(game_id=g,t=z["t"],matches=hits))
            else:train.append(g)
        assert train and set(train).isdisjoint(test);tg=set(train)
        plans[name]=dict(train_cohorts=list(a),test_cohort=b,train_games=train,test_games=test,training_exclusions=excluded,
            train_transitions=sum(r["game_id"] in tg for c in a for r in labels[c]),test_transitions=len(labels[b]),test_inputs=len(packets[b]))
    return packets,labels,plans
def main():
    pk,truth,plans=build(lines(OUT/"transition_dataset.jsonl.gz"),get(OUT/"game_identities.json"))
    for c in "UVN":
        gzrows(OUT/"inputs"/(c+".jsonl.gz"),pk[c]);gzrows(OUT/"labels"/(c+".jsonl.gz"),truth[c])
    for n,p in plans.items():
        games=set(p["train_games"]);train=sorted((y for c in p["train_cohorts"] for y in truth[c] if y["game_id"] in games),key=lambda y:y["transition_id"])
        gzrows(OUT/"training"/(n+".jsonl.gz"),train);p["training_packet_sha256"]=fh(OUT/"training"/(n+".jsonl.gz"))
    put(OUT/"split_manifest.json",dict(baseline=START,source=fh(OUT/"transition_dataset.jsonl.gz"),plans=plans,
        inputs={c:fh(OUT/"inputs"/(c+".jsonl.gz")) for c in "UVN"},labels={c:fh(OUT/"labels"/(c+".jsonl.gz")) for c in "UVN"}))
    for n,q in plans.items():print(n,len(q["train_games"]),len(q["training_exclusions"]),q["train_transitions"],q["test_transitions"])
if __name__=="__main__":main()
