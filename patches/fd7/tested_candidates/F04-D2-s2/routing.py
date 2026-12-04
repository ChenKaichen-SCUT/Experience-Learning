def run(args, get_seen_document):
    pending = int(args.get("pending_calls") or 0)
    remaining = int(args.get("remaining_operations") or 0)
    visible = bool(args.get("visible"))
    visible_final = bool(args.get("visible_final"))

    # If the branch is about to end with tool work still pending and no
    # visible answer, let the original dispatcher execute those calls.
    # Otherwise preserve the original final/dispatch handling.
    if pending > 0 and remaining > 0 and not visible and not visible_final:
        return "dispatch"
    return "original"