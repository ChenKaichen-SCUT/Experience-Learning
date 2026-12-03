import re


def run(args, get_seen_document):
    docid = str(args.get('docid', '')).strip()
    query = str(args.get('query', '')).strip()
    try:
        max_matches = int(args.get('max_matches', 20))
    except Exception:
        max_matches = 20
    max_matches = max(1, min(max_matches, 50))
    try:
        context_lines = int(args.get('context_lines', 1))
    except Exception:
        context_lines = 1
    context_lines = max(0, min(context_lines, 3))

    if not docid:
        return {'error': 'docid is required'}

    try:
        text = get_seen_document(docid)
    except Exception as exc:
        return {'error': 'cannot access document %r: %s' % (docid, exc)}

    if not isinstance(text, str):
        text = str(text)
    lines = text.splitlines()
    if not lines:
        return {'docid': docid, 'line_count': 0, 'query': query, 'matches': []}

    if not query:
        preview = lines[: min(60, len(lines))]
        return {
            'docid': docid,
            'line_count': len(lines),
            'query': '',
            'matches': [{'line': i + 1, 'text': line[:500]} for i, line in enumerate(preview)],
        }

    qlow = query.lower()
    terms = [t for t in re.findall(r"[A-Za-z0-9_'-]+", qlow) if len(t) > 1]
    if not terms:
        terms = [qlow]

    scored = []
    for i, line in enumerate(lines):
        low = line.lower()
        score = 0
        if qlow in low:
            score += 20
        for term in terms:
            count = low.count(term)
            if count:
                score += count
        if score:
            scored.append((score, i))

    if not scored:
        preview = lines[: min(30, len(lines))]
        return {
            'docid': docid,
            'line_count': len(lines),
            'query': query,
            'matches': [],
            'preview': [{'line': i + 1, 'text': line[:500]} for i, line in enumerate(preview)],
            'note': 'No keyword matches; showing document head.',
        }

    scored.sort(key=lambda item: (-item[0], item[1]))
    selected = []
    seen = set()
    for _, index in scored[:max_matches]:
        start = max(0, index - context_lines)
        end = min(len(lines), index + context_lines + 1)
        for j in range(start, end):
            if j not in seen:
                seen.add(j)
                selected.append(j)

    selected.sort()
    matches = []
    for index in selected:
        line = lines[index]
        if len(line) > 500:
            line = line[:497] + '...'
        matches.append({'line': index + 1, 'text': line})

    return {
        'docid': docid,
        'line_count': len(lines),
        'query': query,
        'match_count': len(scored),
        'matches': matches,
    }
