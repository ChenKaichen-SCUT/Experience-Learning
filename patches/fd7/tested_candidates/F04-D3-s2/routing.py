def run(args, get_seen_document):
    pending = args.get('pending_calls', 0) or 0
    try:
        pending = int(pending)
    except Exception:
        return 'original'
    if pending <= 0:
        return 'original'
    if bool(args.get('visible_final')):
        return 'original'
    finish = str(args.get('finish_reason') or '')
    if finish != 'tool_calls':
        return 'original'
    remaining = args.get('remaining_operations', None)
    try:
        remaining = int(remaining)
    except Exception:
        return 'original'
    if remaining < pending:
        return 'original'
    return 'dispatch'
