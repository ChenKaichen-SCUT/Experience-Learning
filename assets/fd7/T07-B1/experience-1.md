## READ — extract from a document you already found

[F-013] :: **Task**: The question asks for a specific figure, date, name or quoted statement that lives inside a NAMED article/report/page, and the search snippets show the right document but are truncated before the answering passage.
**Pre-search state**: One docid keeps reappearing at the top of the result list, but its snippet only carries page chrome / the opening paragraph, and the requested detail is never visible.
**Good move**: Stop searching and call `read_document(docid, pattern)` on the docid that keeps reappearing, with the pattern being two or three plain words taken from the quantity being asked for (the subject term plus a wording like heard / aware / familiar / percent / total). The tool returns the matching sentences from that document's full stored text so the figure can be read verbatim instead of guessed.
**Bad move**: Re-issuing the same clue bundle with cosmetic synonyms over and over, or committing a plausible-looking number that merely happened to be visible in the snippet.
**Caveat**: Only docids already returned by search in this task can be read. If the pattern matches nothing, retry with a shorter pattern, or omit the pattern to read the head of the document.

[D-007] :: **Rule**: Never commit a number just because it appears somewhere in the retrieved text — check that the SENTENCE carrying it has the same subject as the question.
**Why**: A single poll/statistics article reports many percentages side by side (share who misremember one detail, share who misremember another, share who have heard of the phenomenon at all). Quoting a figure that belongs to a neighbouring sub-question, as the answer to the one actually asked, produces a confidently wrong final answer even though the right document and the right figure were both in hand.
**Apply when**: The question asks 'what percentage / how many / what share ...' and the source is a survey, poll, ranking or statistics page.
**Do NOT**: Do not take the first or most prominent percentage in the snippet; locate the sentence whose subject matches the asked quantity, quote that sentence in the reasoning, then commit its figure.

[D-008] :: **Rule**: A recurring identical docid across several differently-worded queries is proof that the target document has been found — switch from searching to reading it.
**Why**: Dense retrieval keeps returning the same top document; further rephrasings cannot add information that is not already in the snippet, they only burn the search budget. The missing detail sits in the document body and needs extraction, not another query.
**Apply when**: The same docid occupies the top hit (or the top few) of three or more searches.
**Do NOT**: Do not keep varying the wording of the same clue bundle hoping a different snippet will appear, and do not re-derive the candidate from scratch.

[T-001] :: **Task**: Descriptors of publication timing ('an article published in the evening', 'morning edition', 'published on a Tuesday') are metadata disambiguators between candidate articles, not search keywords.
**Apply when**: The question describes when a source appeared but the title/author/publisher clues already identify the article.
**Do NOT**: Do not spend searches on the timing descriptor; confirm it from the document's own timestamp once the article is in hand.