def run(args, get_seen_document):
    pending = int(args.get("pending_calls") or 0)
    visible = bool(args.get("visible"))
    visible_final = bool(args.get("visible_final"))
    finish_reason = args.get("finish_reason") or ""
    if pending > 0 and not visible and not visible_final and finish_reason == "tool_calls":
        return "dispatch"
    return "original"
