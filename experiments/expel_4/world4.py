"""Data-directory adapter only. Evaluation mode, seed, engine and processing stay fixed."""
from shared4 import ROOT,ZERO,OUT,WORK,configure,fh,raw,get


def worker(split,label):
    import games1
    from environment import UnseenWorker
    configure()
    if split in ("valid_seen","valid_unseen"):
        return games1.worker_for(split,"e4-"+label)
    assert split in ("valid_train","train")
    w=UnseenWorker("e4-"+label)
    base=ZERO.parent/"world_worker.py"
    src=base.read_bytes()
    src=src.replace(b'Path("/data/json_2.1.1/valid_unseen")',f'Path("/data/json_2.1.1/{split}")'.encode())
    anchor=b'        cfg["env"].update'
    assert src.count(anchor)==1
    src=src.replace(anchor,b'        cfg["dataset"]["eval_ood_data_path"] = str(old.BASE)\n'+anchor)
    path=WORK/(split+"_worker.py")
    if not path.exists() or path.read_bytes()!=src: raw(path,src)
    i=next(i for i,a in enumerate(w.args) if "target=/worker.py" in a)
    w.args[i]=f"type=bind,source={path},target=/worker.py,readonly"
    return w
