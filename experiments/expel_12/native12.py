"""Run a collection entry point using the repository's pinned extra dependency directories."""
import runpy
from common12 import HERE,envpaths,sys
if __name__=="__main__":
    target=sys.argv.pop(1)
    if target not in {"generate_experience_candidate.py","controlled_candidate_branch.py","audit_vectors.py"}:raise ValueError(target)
    sys.path.extend(envpaths())
    sys.argv[0]=str(HERE/target)
    runpy.run_path(sys.argv[0],run_name="__main__")
