import re


def run(args, get_seen_document):
    docids = args.get("docids") or []
    if isinstance(docids, str):
        docids = [docids]
    pattern = args.get("pattern") or ""
    try:
        context = int(args.get("context", 100))
    except Exception:
        context = 100
    context = max(0, min(context, 600))
    try:
        max_matches = int(args.get("max_matches", 10))
    except Exception:
        max_matches = 10
    max_matches = max(1, min(max_matches, 40))
    if not pattern:
        return {"error": "missing 'pattern'"}
    try:
        rx = re.compile(pattern, re.IGNORECASE)
    except re.error:
        rx = re.compile(re.escape(pattern), re.IGNORECASE)

    documents = []
    errors = []
    total = 0
    for docid in list(docids)[:20]:
        try:
            text = get_seen_document(str(docid))
        except Exception as exc:
            errors.append({"docid": str(docid), "error": type(exc).__name__})
            continue
        if not isinstance(text, str):
            text = str(text)
        flat = re.sub(r"\s+", " ", text)
        matches = []
        count = 0
        for m in rx.finditer(flat):
            count += 1
            if len(matches) < max_matches:
                start = max(0, m.start() - context)
                end = min(len(flat), m.end() + context)
                matches.append({
                    "offset": m.start(),
                    "match": m.group(0)[:200],
                    "context": flat[start:end],
                })
        total += count
        documents.append({
            "docid": str(docid),
            "length": len(flat),
            "match_count": count,
            "matches": matches,
        })
    return {
        "pattern": pattern,
        "total_matches": total,
        "documents": documents,
        "errors": errors,
    }
