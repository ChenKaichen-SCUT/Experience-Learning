def run(args, get_seen_document):
    pending = args.get('pending_calls', 0) or 0
    try:
        pending = int(pending)
    except Exception:
        pending = 0
    if pending > 0 and not bool(args.get('visible_final')):
        return 'dispatch'
    return 'original'
