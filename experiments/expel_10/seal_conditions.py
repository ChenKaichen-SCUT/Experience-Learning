"""Seal all original sensor/HTTP evidence before calculating pooled outcomes."""
from common10 import *
def seal():
    fs=sorted((OUT/"controlled_raw").glob("*/*.gz"));assert len(fs)==64
    locked(OUT/"controlled_raw_seal.json",dict(freeze=fh(OUT/"controlled_execution_freeze.json"),files={rel(f):fh(f) for f in fs},paths=64))
if __name__=="__main__":seal()

