def run(args, get_seen_document):
    pending = int(args.get("pending_calls") or 0)
    remaining = int(args.get("remaining_operations") or 0)
    visible_final = bool(args.get("visible_final"))

    # Preserve normal final-answer handling whenever the reply is already final.
    if visible_final:
        return "original"

    # Near budget exhaustion, do not strand pending tool calls. Dispatch them
    # so the normal loop can observe their results and continue or finish.
    if pending > 0 and remaining <= max(1, pending) * 2:
        return "dispatch"

    return "original"
