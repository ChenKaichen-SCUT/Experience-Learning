import re

def _excerpt_around(text, query, max_chars):
    low = text.lower()
    q = query.lower()
    positions = []
    start = 0
    while True:
        i = low.find(q, start)
        if i < 0:
            break
        positions.append(i)
        start = i + max(1, len(q))
        if len(positions) >= 8:
            break
    if not positions:
        terms = [t for t in re.findall(r'[A-Za-z0-9%$€£.,-]+', q) if len(t) > 2]
        for term in terms[:8]:
            start = 0
            while True:
                i = low.find(term, start)
                if i < 0:
                    break
                positions.append(i)
                start = i + max(1, len(term))
                if len(positions) >= 8:
                    break
            if len(positions) >= 8:
                break
    if not positions:
        return text[:max_chars]
    windows = []
    for pos in positions[:8]:
        left = max(0, pos - max_chars // 3)
        right = min(len(text), pos + max_chars // 2)
        windows.append((left, right))
    windows.sort()
    merged = []
    for left, right in windows:
        if not merged or left > merged[-1][1] + 80:
            merged.append([left, right])
        else:
            merged[-1][1] = max(merged[-1][1], right)
    parts = []
    for left, right in merged:
        if left > 0:
            parts.append('...')
        parts.append(text[left:right])
        if right < len(text):
            parts.append('...')
    out = '\n'.join(parts)
    return out[:max_chars]

def run(args, get_seen_document):
    docid = args.get('docid')
    if not isinstance(docid, str) or not docid.strip():
        return {'error': 'docid is required'}
    docid = docid.strip()
    try:
        text = get_seen_document(docid)
    except Exception as exc:
        return {'error': 'unable to read docid %r: %s' % (docid, exc)}
    if text is None:
        return {'error': 'no document found for docid %r' % (docid,)}
    if not isinstance(text, str):
        text = str(text)
    try:
        max_chars = int(args.get('max_chars', 12000))
    except Exception:
        max_chars = 12000
    max_chars = max(1000, min(max_chars, 50000))
    query = args.get('query')
    if isinstance(query, str) and query.strip():
        excerpt = _excerpt_around(text, query.strip(), max_chars)
        return {
            'docid': docid,
            'query': query.strip(),
            'length': len(text),
            'text': excerpt,
            'truncated': len(excerpt) < len(text),
        }
    excerpt = text[:max_chars]
    return {
        'docid': docid,
        'length': len(text),
        'text': excerpt,
        'truncated': len(excerpt) < len(text),
    }