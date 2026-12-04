def run(args, get_seen_document):
    if args['finish_reason'] == 'tool_calls' and args['pending_calls'] > 0:
        return 'dispatch'
    return 'original'
