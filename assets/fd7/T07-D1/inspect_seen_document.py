import re

def run(args, get_seen_document):
    docid = args.get('docid')
    if not isinstance(docid, str) or not docid.strip():
        return {'error': 'docid is required'}
    docid = docid.strip()
    try:
        doc = get_seen_document(docid)
    except Exception as e:
        return {'error': type(e).__name__ + ': ' + str(e)}
    if not isinstance(doc, str):
        doc = str(doc)
    terms = args.get('terms') or []
    if isinstance(terms, str):
        terms = [terms]
    terms = [t.strip() for t in terms if isinstance(t, str) and t.strip()]
    try:
        window = int(args.get('window', 180))
    except Exception:
        window = 180
    window = max(20, min(1000, window))
    try:
        max_matches = int(args.get('max_matches', 20))
    except Exception:
        max_matches = 20
    max_matches = max(1, min(100, max_matches))
    include_pct = bool(args.get('include_percent_contexts', True))

    def ctx(start, end):
        s = max(0, start - window)
        e = min(len(doc), end + window)
        return re.sub(r'\s+', ' ', doc[s:e]).strip()

    matches = []
    seen = set()
    for term in terms:
        for m in re.finditer(re.escape(term), doc, flags=re.IGNORECASE):
            key = (m.start(), m.end(), term.lower())
            if key in seen:
                continue
            seen.add(key)
            matches.append({
                'term': term,
                'start': m.start(),
                'end': m.end(),
                'context': ctx(m.start(), m.end()),
            })
            if len(matches) >= max_matches:
                break
        if len(matches) >= max_matches:
            break

    percent_contexts = []
    if include_pct:
        pat = r'(?:\d+(?:\.\d+)?\s*%|\bpercent(?:age)?\b|\bper cent\b)'
        for m in re.finditer(pat, doc, flags=re.IGNORECASE):
            percent_contexts.append({
                'match': m.group(0),
                'start': m.start(),
                'end': m.end(),
                'context': ctx(m.start(), m.end()),
            })
            if len(percent_contexts) >= max_matches:
                break

    return {
        'docid': docid,
        'doc_len': len(doc),
        'terms': terms,
        'matches': matches,
        'percent_contexts': percent_contexts,
        'truncated_matches': len(matches) >= max_matches,
        'truncated_percent_contexts': len(percent_contexts) >= max_matches,
    }