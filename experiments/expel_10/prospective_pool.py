"""Freeze a superset of every possible future test identity before arbitration training."""
from common10 import *
def main():
    old=get(E[4]/"independent_test_manifest.json")
    e0=get(E[0]/"test_manifest.json");e1=get(E[1]/"independent_manifest.json")
    past={r["path"] for r in e0["prior_identities"]+e0["games"]+e0["excluded"]+e1["games"]+e1["exclusions"]+old["games"]+old["exclusions"]}
    data=ROOT/".local/alf0/data/json_2.1.1";order={}
    for split in ("valid_train","train"):
        base=data/split;ids=[th(p.relative_to(base).as_posix()) for p in base.rglob("game.tw-pddl") if p.relative_to(base).as_posix() not in past]
        order[split]=sorted(ids,key=lambda gid:tag([42,gid]))
    universe={g for seq in order.values() for g in seq};assert universe.isdisjoint(g["game_id"] for g in old["games"])
    locked(OUT/"prospective_pool.json",dict(ordered=order,prior_paths=tag(sorted(past)),identity_screen=fh(HERE/"prepare_new_games.py"),config=fh(HERE/"design.json"),N_ids_disjoint=True))
if __name__=="__main__":main()

