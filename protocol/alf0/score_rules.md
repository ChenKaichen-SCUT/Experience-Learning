# ALF0 scoring and admission

Every scheduled repeat starts from an independent official train reset. One sampled response uses one decision. Each accepted single text command produces exactly one official step, including commands that the environment rejects. A format error receives the fixed neutral response and consumes one decision without a step. STOP voluntarily ends an unwon game. No second draw or edit of a response is permitted.

Check the official boolean won first, including on step 50. Otherwise 50 decisions or 50 environment steps is budget_exhausted, an earlier normal environment termination is env_terminal_not_won, and an explicit STOP is agent_stop. These three unwon outcomes score zero. Context, transport or state uncertainty is technical_unknown, and a slot with no formal decision attempted is not_started. Retain all twelve slots and separate uncertainty. Reward and done alone never establish a win.

A provisional admission requires twelve auditable outcomes, working isolation and scoring, at least three wins and three real failures across at least two games on each side, with failures not dominated by engineering. Prefer two mixed games with actionable contrasts. Without sufficient within-game contrasts, distinguish platform feasibility from learnability. The time targets of five minutes median and sixty minutes total are descriptive. A single train example per task family cannot establish population performance.

The optional post-seal menu diagnostic requires command/format-dominated failures in at least two different games and uncertainty remaining after checking the original grammar and the available command list. At most two earliest eligible prefixes, two one-step conditions each. No continuation, scoring model or learning. End at ALF0.
