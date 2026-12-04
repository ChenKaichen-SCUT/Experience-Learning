def run(args, get_seen_document):
    pending = args.get("pending_calls") or 0
    try:
        pending = int(pending)
    except Exception:
        pending = 0
    visible = bool(args.get("visible"))
    visible_final = bool(args.get("visible_final"))
    if pending > 0 and not visible and not visible_final:
        return "dispatch"
    return "original"
