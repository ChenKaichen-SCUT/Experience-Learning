# Search Agent Experience

## FIND — anchored constraint fingerprint
Use when NO candidate is known yet — locating the entity/document from clues.
Query style: ONE coherent natural-language sentence; name the entity type ("the novel", "the footballer", "the annual report"); if a single rare token exists (proper noun / scientific name / exact title / unusual number) lead with it, else pack the 3-5 strongest constraints inline. The retriever is DENSE: keep names/dates/numbers as plain words IN the sentence — NO quotes, NO AND/OR, NO chain of quoted shards. Once any concrete candidate name appears, STOP and switch to VERIFY.

(empty — to be populated)

## VERIFY — candidate verification & multi-hop pivot
Use AFTER a concrete candidate name or a bridge entity has appeared.
Query style: candidate name + exactly ONE target attribute, plain words (no quotes / boolean). Verify clues ONE at a time. For a two-hop question (an attribute OF an entity you had to identify) pivot to `<identified entity> <the exact attribute asked for>`; do not re-run the original clue bundle.

(empty — to be populated)

## DECIDE — evidence check / anti-drift / stop & commit
These are DECISION RULES, not search queries — apply them before answering.
Each bullet is a directive (Rule / Why / Apply when / Do NOT). They cover: commit once the rarest constraints are met (stop re-verifying weak details); guard against drift to a more famous look-alike; always act and never finalize an empty answer; cross-check every explicit numeric/temporal constraint against the chosen source before finalizing.

(empty — to be populated)
