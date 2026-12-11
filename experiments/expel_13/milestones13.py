"""SHA-256 of original tagged source, release evidence and all archived E7 embedding shards."""
from common13 import *

def calculate():
    result={}
    for label,commit in TAGS.items():
        phase=int(label.split("-")[1])
        folder=E[phase].parent
        contents=git("ls-tree","-r","--name-only",commit,"--",rel(folder)).splitlines()
        paths=[]
        for name in contents:
            p=ROOT/name
            internal=p.relative_to(folder).as_posix()
            if "outputs/" not in internal or p.suffix==".npz" or p.name in ("release_manifest.json","action_experience_bank.jsonl.gz","retrieval_index.jsonl.gz") or "REPORT.md" in p.name or "INVESTIGATION.md" in p.name or (phase==7 and internal.startswith("outputs/embeddings/")):
                paths.append(p)
        entries=files(paths)
        if phase==7:
            old=get(E[7]/"release_manifest.json")
            for n,digest in old["outputs"].items():
                if n.startswith("embeddings/"):assert entries[rel(E[7]/n)]==digest
            assert all(entries[rel(folder/n)]==digest for n,digest in old["source"].items())
        result[label]=dict(commit=commit,commit_content_sha256=sha(subprocess.check_output(["git","cat-file","commit",commit],cwd=ROOT)),
                           annotated_tag_sha256=sha(subprocess.check_output(["git","cat-file","tag",label],cwd=ROOT)),files=entries)
    return result
if __name__=="__main__":locked(OUT/"milestone_source_hashes.json",calculate())
