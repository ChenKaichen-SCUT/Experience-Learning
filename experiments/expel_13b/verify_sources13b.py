import argparse
from common13b import *
from reselect13b import metadata,METADATA
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--archives",required=True);a=p.parse_args()
    raw_metadata=metadata(a.archives)
    assert raw_metadata==lines(OUT/METADATA)
    print("Verified original metadata for",len(raw_metadata),"static-opening matches.")
