import re


def run(args, get_seen_document):
    if not isinstance(args, dict):
        return "ERROR: pass an object with a 'docid' field."
    docid = str(args.get("docid", "")).strip()
    if not docid:
        return "ERROR: pass the docid of a document already returned by search."
    try:
        text = get_seen_document(docid)
    except Exception as exc:
        return (
            "ERROR: document %r is not available (%s). Only docids returned by "
            "search earlier in this task can be read." % (docid, type(exc).__name__)
        )
    if not isinstance(text, str):
        text = str(text)
    if not text.strip():
        return "Document %s is empty." % docid

    try:
        max_chars = int(args.get("max_chars") or 6000)
    except Exception:
        max_chars = 6000
    max_chars = max(500, min(max_chars, 20000))

    pattern = args.get("pattern")
    pattern = pattern.strip() if isinstance(pattern, str) else ""
    if pattern:
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            return "ERROR: invalid pattern (%s). Use plain words or a simple expression." % exc
        lines = text.splitlines()
        blocks = []
        for i, line in enumerate(lines):
            if rx.search(line):
                lo = max(0, i - 1)
                hi = min(len(lines), i + 2)
                block = "\n".join(lines[lo:hi]).strip()
                if block and block not in blocks:
                    blocks.append(block)
        if not blocks:
            return (
                "No line of document %s matched %r (document is %d characters). "
                "Try a shorter or simpler pattern, or omit the pattern to read the "
                "beginning of the document." % (docid, pattern, len(text))
            )
        joined = "\n---\n".join(blocks)
        if len(joined) > max_chars:
            joined = joined[:max_chars] + "\n...[truncated]"
        return "Matches in document %s:\n%s" % (docid, joined)

    head = text[:max_chars]
    if len(text) > max_chars:
        head += (
            "\n...[truncated; document is %d characters. Pass a 'pattern' to "
            "target a specific passage.]" % len(text)
        )
    return "Document %s (%d characters):\n%s" % (docid, len(text), head)