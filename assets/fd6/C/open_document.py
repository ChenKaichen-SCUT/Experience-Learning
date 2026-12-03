def run(args, get_seen_document):
    import re
    docid = str(args.get('docid', '') or '').strip()
    keyword = str(args.get('keyword', '') or '').strip()
    if not docid:
        return {'error': 'a docid is required'}
    try:
        text = get_seen_document(docid)
    except Exception as e:
        return {'error': 'could not open document %s: %s: %s' % (docid, type(e).__name__, e)}
    if text is None:
        return {'error': 'document %s is not available' % docid}
    text = str(text)
    if keyword:
        low = text.lower()
        kw = keyword.lower()
        passages = []
        start = 0
        while True:
            i = low.find(kw, start)
            if i < 0:
                break
            s = max(0, i - 400)
            e = min(len(text), i + len(kw) + 400)
            passages.append(re.sub(r'\s+', ' ', text[s:e]).strip())
            start = i + len(kw)
            if len(passages) >= 8:
                break
        if passages:
            return {'docid': docid, 'keyword': keyword, 'num_matches': len(passages), 'passages': passages}
        return {'docid': docid, 'keyword': keyword, 'num_matches': 0, 'note': 'keyword not found; returning document head', 'head': text[:3000]}
    cap = 20000
    return {'docid': docid, 'length': len(text), 'truncated': len(text) > cap, 'text': text[:cap]}
