def run(args, get_seen_document):
    docid = args.get("docid")
    if not isinstance(docid, str) or not docid:
        return "ERROR: docid must be a non-empty string."
    try:
        text = get_seen_document(docid)
    except Exception as e:
        return "ERROR: could not read document %r: %s" % (docid, e)
    if not isinstance(text, str):
        return "ERROR: document %r did not return text." % docid
    start = args.get("start", 0)
    length = args.get("length", None)
    if not isinstance(start, int) or start < 0:
        start = 0
    if length is not None and (not isinstance(length, int) or length < 0):
        length = None
    if start or length is not None:
        end = None if length is None else start + length
        text = text[start:end]
    return text