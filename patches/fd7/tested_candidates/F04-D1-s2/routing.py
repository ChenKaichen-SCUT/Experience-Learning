def run(args, get_seen_document):
    pending = int(args.get("pending_calls") or 0)
    visible_final = bool(args.get("visible_final"))
    if pending > 0 and not visible_final:
        return "dispatch"
    return "original"
