## READ — open the full source when a snippet is truncated
[F-013] :: **Task**: Answer a fact that lives inside a document already returned by search, when the snippet is cut off before the answer-bearing sentence.
**Pre-search state**: A candidate docid is visible, but its snippet stops at the title/lead and omits the exact statistic, date, name, or quotation.
**Good action**: Call `read_document(docid=<id>, query=<short target terms>)` once on the best-matching docid, then extract the answer from the returned body or excerpt. Prefer the top-ranked or authoritative hit.
**Bad action**: Re-issuing the same query or synonyms, or firing many numeric guesses, because the snippet was truncated; this re-retrieves the same capped snippet and burns the budget without revealing the fact.
**Caveat**: Only use docids already returned in this task. Do not read many documents speculatively; one targeted read of the best hit is usually enough.

[D-007] :: **Rule**: When a snippet is visibly cut off before the needed number or phrase, treat it as a display/retrieval-format problem, not a missing-document problem. Use the document reader once; never fill the gap with a guessed number.
**Why**: A capped snippet can hide the only sentence containing the answer; repeated searches return the same cap.
**Apply when**: The answer is a statistic, date, exact phrase, or name and the visible snippet ends mid-title or mid-lead.
**Do NOT**: Do not answer with a guessed numeric value, and do not spend multiple turns searching the same clue with different number guesses.