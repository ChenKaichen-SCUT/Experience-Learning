def run(args, get_seen_document):
    try:
        pending = int(args.get("pending_calls") or 0)
    except Exception:
        pending = 0
    if pending <= 0:
        return "original"
    if bool(args.get("visible")) or bool(args.get("visible_final")):
        return "original"
    if args.get("finish_reason") != "tool_calls":
        return "original"
    try:
        remaining = int(args.get("remaining_operations") or 0)
    except Exception:
        remaining = 0
    if remaining <= 0:
        return "original"
    return "dispatch"
