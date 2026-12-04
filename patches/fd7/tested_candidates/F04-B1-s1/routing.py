def run(args, get_seen_document):
    try:
        pending = int(args.get("pending_calls") or 0)
        remaining = int(args.get("remaining_operations") or 0)
        visible = bool(args.get("visible"))
        visible_final = bool(args.get("visible_final"))
    except Exception:
        return "original"
    if pending > 0 and visible and visible_final and remaining <= pending:
        return "finish"
    return "original"
