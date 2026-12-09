"""Identity-only routing manifest. This stage does not open any N-game execution receipt."""
from common6 import *
def build():
    old=get(E4/"independent_test_manifest.json")["games"];prior=get(E5/"pilot_manifest.json")["selected"]
    exclude={r["game_id"] for r in prior};assert len(exclude)==48
    fields=("task_id","game_id","path","game_sha256","split","task_type","reset_sha256")
    allrows=sorted([dict(**{k:g[k] for k in fields},order_hash=tag([42,g["game_id"]])) for g in old if g["game_id"] not in exclude],key=lambda z:(z["order_hash"],z["game_id"]))
    assert len(old)==128 and len(allrows)==80 and len({r["game_id"] for r in allrows})==80
    return dict(base=START,seed=42,source_games=128,excluded_ExpeL5_pilot=sorted(exclude),eligible=80,
        order="SHA256 of compact UTF-8 JSON [42, true game_id], ascending",selected=allrows[:32],held_out=[r["game_id"] for r in allrows[32:]])
if __name__=="__main__":locked(OUT/"pilot_manifest.json",build())
