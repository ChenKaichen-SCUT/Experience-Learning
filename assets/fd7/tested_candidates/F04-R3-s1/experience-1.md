Search discipline and termination:
- Treat search results as evidence, not as a reason to keep paraphrasing. When several consecutive batches return only already-seen or irrelevant material, change strategy or commit to a best-effort answer from the evidence you have.
- Do not spend the final operations on a new tool-call batch. Before the operation budget is nearly exhausted, stop searching and produce the required visible final answer.
- A turn must not end with pending tool calls when no further tool execution is possible. If you cannot execute more searches, write the final answer in the required format using the best available evidence.
- Keep final-answer formatting separate from search success: an uncertain answer is better than no visible answer.