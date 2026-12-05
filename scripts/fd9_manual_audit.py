"""Post-freeze comparison of the actual manuals, with identifiers for qualitative reading."""

import re

from fd9_common import MANUAL, A, R, lock, upstream, verified_asset


def compare_manuals():
    f = verified_asset()
    upstream()
    from search_ttl.experience.staged_playbook import STAGES, StagedPlaybook

    def bullets(text):
        book = StagedPlaybook.from_text(text)
        return [b for s in book.list_sections() for b in book.read_section(s.name)]

    l = (A / "L.md").read_text(encoding="utf8")
    k = (A / "K.md").read_text(encoding="utf8")
    official = MANUAL.read_text(encoding="utf8")
    left = bullets(l)
    right = bullets(official)
    assert all(
        v in s for x in STAGES.values() for v in x["desc"] for s in (k, l, official)
    )

    def words(text):
        return re.findall(r"[a-z]+", text.lower())

    def grams(w):
        return set(zip(w, w[1:], w[2:]))

    def sim(a, b):
        return len(a & b) / len(a | b) if a or b else 0

    out = []
    for b in left:
        w = words(b.content)
        g = grams(w)
        pairs = sorted(
            ((sim(g, grams(words(o.content))), o.bullet_id) for o in right),
            key=lambda x: (-x[0], x[1]),
        )
        out.append(
            {
                "learned": b.bullet_id,
                "stage": b.section,
                "exact_matches_in_F": [
                    o.bullet_id for o in right if words(o.content) == w
                ],
                "same_stage_as_each_candidate": {
                    x[1]: next(
                        o.section == b.section for o in right if o.bullet_id == x[1]
                    )
                    for x in pairs[:3]
                },
                "closest_by_three_word_overlap": [
                    {"official": oid, "three_gram_jaccard": round(value, 4)}
                    for value, oid in pairs[:3]
                ],
                "skeleton_three_gram_jaccard": round(sim(g, grams(words(k))), 4),
            }
        )
    return lock(
        R / "manual_comparison.json",
        {
            "learned_bullets": len(left),
            "official_bullets": len(right),
            "fixed_stage_preambles_identical": True,
            "same_K_L_rendered_system": f["identical_K_L"],
            "per_arm": f["arms"],
            "lexical_neighbors": out,
            "scope": "Exact and contiguous three-word overlap, after final L freeze. Lexical overlap is only a reading aid. Conceptual overlap is described separately by the reviewer.",
        },
    )
