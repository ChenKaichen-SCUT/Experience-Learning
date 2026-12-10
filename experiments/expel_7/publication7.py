"""Git blobs at each immutable boundary, including all nine models before scoring."""
import subprocess
from common7 import *
ENGINEERING="ff7636485c351b8b0b830470ac9642950e1ebebf"
REGISTER="a61874a47044ca89f615759cefa129359032a527"
def main():
    def g(*a):return subprocess.check_output(["git",*a],cwd=ROOT,text=True).strip()
    prev=START;ss=[]
    for n,k in (("engineering",ENGINEERING),("registration",REGISTER),*[(s,(WORK/(s+"_commit.txt")).read_text().strip()) for s in ("features","models","forecasts")]):
        assert g("rev-parse",k+"^")==prev
        files=g("diff-tree","--no-commit-id","-r","--name-only",k).splitlines();assert files and all(f.startswith("experiments/expel_7/") for f in files)
        assert not g("diff","--name-only",k,"--",*files)
        ss.append(dict(stage=n,commit=k,files=files));prev=k
    put(OUT/"publication_stages.json",ss)
if __name__=="__main__":main()
