"""Record the annotated local and remote milestone without overwriting a tag."""
import argparse
import subprocess
from common8 import *

def record(proxy=None):
    git = ["git", *(["-c", "http.https://github.com.proxy=" + proxy] if proxy else [])]
    def g(*args):
        return subprocess.check_output([*git, *args], cwd=ROOT).decode().strip()
    ref = "refs/tags/" + TAG
    remote = {s.split()[1]: s.split()[0] for s in g("ls-remote", REMOTE, ref + "*").splitlines()}
    assert g("rev-parse", ref + "^{commit}") == remote[ref + "^{}"] == BASE
    assert g("cat-file", "-t", ref) == "tag" and remote[ref] == g("rev-parse", ref)
    manifest = get(OLDOUT / "trained_predictor_manifest.json")["models"]
    oldfiles = ["transition_dataset.jsonl.gz", "source_episode_index.jsonl.gz", "game_identities.json",
                "split_manifest.json", "candidate_effect_pairs.jsonl.gz", "terminal_contrast_results.jsonl.gz",
                "trained_predictor_manifest.json", "feature_config.json", "feature_freeze.json",
                "embeddings/inputs/manifest.json", "release_manifest.json"]
    oldfiles += ["features/" + s + ".jsonl.gz" for s in "UVN"]
    for s in SPLITS:
        oldfiles.extend(["predictions/" + s + "/forecasts.jsonl.gz", "models/" + s + "/M2/fit.json",
                         "models/" + s + "/M2/parameters.npz"])
    h = digest_files(OLDOUT, oldfiles)
    for s in SPLITS:
        assert h["models/" + s + "/M2/parameters.npz"] == manifest[s]["M2"]["parameters"]
    put(OUT / "checkpoint_manifest.json", dict(commit=BASE, tag=TAG, annotated_tag_object=remote[ref],
        remote=REMOTE, remote_peeled_commit=remote[ref+"^{}"], expel7_tree=g("rev-parse", BASE+":experiments/expel_7"),
        tracked_milestone_files=len(g("ls-tree", "-r", "--name-only", BASE, "--", "experiments/expel_7").splitlines()),
        all_nine_model_hashes={s:{m:v["parameters"] for m,v in x.items()} for s,x in manifest.items()},
        referenced_files=h, preregistration_sha256=fh(HERE/"design.json")))

if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("--proxy"); record(p.parse_args().proxy)
