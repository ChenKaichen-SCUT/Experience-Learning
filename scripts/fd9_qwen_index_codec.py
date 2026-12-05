"""Reversible representation of the complete S21 event index. No query or evidence selection."""

COLUMNS = (
    "Rows stay in the original order. Each row starts [side, turn, event ID, kind]. "
    "Assistant suffix [ordinary-content hash index, native calls]. Indexes are 1-based. "
    "Each native call retains its original [call ID, tool name, arguments]. Count calls consecutively "
    "through both sides. Each tool row ends [native call number, observations]; that call supplies "
    "the identical ID and arguments. Count observations globally in row order starting at 1. "
    "For a search, each observation is [docid] or [docid, earlier identical-text observation number]. "
    "Its rank is its position starting at 1, page is null, and key is event ID + '-r' + rank. "
    "For read_document each observation is [docid, page] with optional earlier identical-text "
    "observation number; its key is the event ID and rank is null. An absent earlier number means "
    "the original observation had no duplicate reference."
)


def pack(events):
    rows, hashes = [], []
    calls, observations = {}, {}
    call_count = 0
    for side, turn, event, kind, *detail in events:
        if kind == "assistant":
            content_hash, batch = detail
            if content_hash not in hashes:
                hashes.append(content_hash)
            for native, name, args in batch:
                call_count += 1
                calls[side, native] = (call_count, name, args)
            rows.append([side, turn, event, kind, hashes.index(content_hash) + 1, batch])
            continue
        assert kind in ("search", "read_document")
        native, args, items = detail
        number, name, original_args = calls[side, native]
        assert name == kind and args == original_args
        encoded = []
        for j, (key, doc, rank, page, previous) in enumerate(items, 1):
            if kind == "search":
                assert key == f"{event}-r{j}" and rank == j and page is None
                item = [doc]
            else:
                assert key == event and rank is None
                item = [doc, page]
            if previous is not None:
                item.append(observations[previous])
            assert key not in observations
            observations[key] = len(observations) + 1
            encoded.append(item)
        rows.append([side, turn, event, kind, number, encoded])
    return {"ordinary_content_hashes": hashes, "rows": rows}


def unpack(encoded):
    hashes = encoded["ordinary_content_hashes"]
    calls, keys, rows = [], [], []
    for side, turn, event, kind, first, data in encoded["rows"]:
        if kind == "assistant":
            calls.extend((side, native, name, args) for native, name, args in data)
            rows.append([side, turn, event, kind, hashes[first - 1], data])
            continue
        from_side, native, name, args = calls[first - 1]
        assert from_side == side and name == kind
        items = []
        for rank, item in enumerate(data, 1):
            if kind == "search":
                key, doc, page = f"{event}-r{rank}", item[0], None
                back = item[1:]
            else:
                assert kind == "read_document"
                key, doc, page, rank = event, item[0], item[1], None
                back = item[2:]
            assert len(back) <= 1
            duplicate = keys[back[0] - 1] if back else None
            items.append([key, doc, rank, page, duplicate])
            keys.append(key)
        rows.append([side, turn, event, kind, native, args, items])
    return rows
