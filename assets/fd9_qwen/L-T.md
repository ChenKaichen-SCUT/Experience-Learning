# Search Agent Experience

## FIND — anchored constraint fingerprint
Use when NO candidate is known yet — locating the entity/document from clues.
Query style: ONE coherent natural-language sentence; name the entity type ("the novel", "the footballer", "the annual report"); if a single rare token exists (proper noun / scientific name / exact title / unusual number) lead with it, else pack the 3-5 strongest constraints inline. The retriever is DENSE: keep names/dates/numbers as plain words IN the sentence — NO quotes, NO AND/OR, NO chain of quoted shards. Once any concrete candidate name appears, STOP and switch to VERIFY.

[F-001] :: When FIND has role/attribute clues but no named candidate, generate specific candidate names consistent with clues. Run dense queries per candidate with hard constraints, reading the first returned document instead of broad role queries.
[F-002] :: When a clue yields a bridge entity but the target artifact is unknown, reserve at least one FIND query for the target using target-side descriptors (year, type, topic). Keep the bridge entity for later VERIFY steps.

## VERIFY — candidate verification & multi-hop pivot
Use AFTER a concrete candidate name or a bridge entity has appeared.
Query style: candidate name + exactly ONE target attribute, plain words (no quotes / boolean). Verify clues ONE at a time. For a two-hop question (an attribute OF an entity you had to identify) pivot to `<identified entity> <the exact attribute asked for>`; do not re-run the original clue bundle.

[V-001] :: When a candidate entity is identified and a search result contains a rare clue but no exact attribute, use read_document on that document to inspect full text before rephrasing queries.
[V-002] :: For multi-hop questions with a fixed discriminator (e.g., birth date), search using the exact attribute label + discriminator + entity category. Read the first document that explicitly states the attribute.
[V-003] :: When a bridge entity has a verified date/attribute but the target isn't in generic lists, verify the bridge date first. Then pivot to a relation/category query including the target attribute wording (e.g., 'naturalized-player category + full birth name').

## DECIDE — evidence check / anti-drift / stop & commit
These are DECISION RULES, not search queries — apply them before answering.
Each bullet is a directive (Rule / Why / Apply when / Do NOT). They cover: commit once the rarest constraints are met (stop re-verifying weak details); guard against drift to a more famous look-alike; always act and never finalize an empty answer; cross-check every explicit numeric/temporal constraint against the chosen source before finalizing.

[D-001] :: When verifying multi-constraint identity questions with exact distribution clues (e.g., N items in year A, M in year B) and a topically plausible candidate document has appeared, retrieve the candidate author's platform index (or equivalent listing) to confirm exact counts. If counts cannot be confirmed for that candidate, treat it as unconfirmed and continue searching rather than finalizing.
