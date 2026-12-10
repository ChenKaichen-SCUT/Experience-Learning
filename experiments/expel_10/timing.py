"""Retain measured stage durations separately; overlapping wall intervals are not additive."""
from common10 import *
def record():
    def span(start,end):
        v=start.stat().st_ctime;w=end.stat().st_mtime
        return dict(seconds=max(0.,w-v),start_evidence=start.name,end_evidence=end.name,measurement="OS creation of first worker log to modification of final stage file",start_unix_seconds=v,end_unix_seconds=w)
    init=min(WORK.glob("*identities*.log"),key=lambda p:p.stat().st_ctime)
    pre=min(WORK.glob("*preflight*.log"),key=lambda p:p.stat().st_ctime)
    put(OUT/"timing_receipt.json",dict(reset_only_screen=span(init,OUT/"new_game_manifest.json"),preflight=span(pre,OUT/"controlled_state_manifest.json"),
        controlled_environment_and_serving_seconds=sum(q["seconds"] for q in lines(WORK/"collection_runs.jsonl")),controlled_timing_source="time.perf_counter in collect(), includes model server initialization and shutdown"))
if __name__=="__main__":record()

