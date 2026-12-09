"""Outcome-independent nested training samples; actual execution costs are joined after the freeze."""
from collections import defaultdict
import math
import random

from policy3 import entropy


def training_sample(name,tasks,rows,fraction,depth,seed):
    # Only public condition identifiers are used by the sampling routine.
    keys=sorted(tasks)
    random.Random(entropy("games",name,seed)).shuffle(keys)
    chosen=sorted(keys[:max(1,math.floor(len(keys)*fraction+0.5))])
    pool=defaultdict(lambda:defaultdict(dict))
    for r in rows:
        pool[r["t"]][r["h"]][r["s"]]=r["id"]
    ids=[]
    for t in chosen:
        by_content=pool[t]
        if depth=="all":
            ids.extend(x for slots in by_content.values() for x in slots.values())
            continue
        options=sorted(by_content)
        random.Random(entropy("contents",name,seed,t)).shuffle(options)
        for h in options[:{"one":1,"two":2}[depth]]:
            slots=by_content[h]
            s=random.Random(entropy("slot",name,seed,t,h)).choice(sorted(slots))
            ids.append(slots[s])
    return chosen,sorted(ids)


def settings(spec,split):
    yield "main",1.0,"all",0
    if split in ("A","B"):
        for frac in spec["fractions"]:
            for depth in spec["depths"]:
                for seed in spec["seeds"]:
                    yield f"f{round(100*frac):03d}-{depth}-r{seed:03d}",frac,depth,seed
