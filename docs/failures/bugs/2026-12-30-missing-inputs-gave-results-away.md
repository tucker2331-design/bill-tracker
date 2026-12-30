## [2026-12-30] Two missing inputs gave the results of 2025 and 2026 bills away
Labels: VA · research · assumed · looking

**What was wrong.** For 2025 and 2026 we held a bill's filed summary, and its official subjects, far more often for one result than the other. The Virginia forecast relearns weekly from its own session, so it learned that a gap means "passes" or "fails".

| Held for | 2024 passed / failed | 2025 passed / failed | 2026 passed / failed |
|---|---|---|---|
| Filed summary (Open States) | 100% / 100% | 42% / 100% | 17% / 99% |
| Official subjects (LIS search) | 87% / 88% | 55% / 0% | 83% / 17% |

**Why.** From 2025 on Open States keeps only a bill's latest summary, so any bill that was amended or passed lost its filed one. The subjects were filled in later, mostly for bills that moved. A code comment already said summaries were short
("926 of 1,624"); nobody asked which bills were missing.
**What it reached.** Every Virginia first-vote score for 2025 and 2026, the replay figure in the War Room, and the accuracy given for the coming Members lists. Old and new figures: [[testing/first_vote]], "The corrected scores". Four more hints of the same kind, reaching every session, were found a day later: [[failures/bugs/2026-12-30-filed-text-held-later-words]].
**What it did not reach.** Pennsylvania, and lists for 2027 bills, which read the state's full file. Those would still have learned the false hint from 2025 and 2026.
**Fix.** `summary_memory.py` reads the state's own file, which keeps every version, and uses a session's summaries only when 98% or more are held. `even_inputs.py subjects` labels every 2025 and 2026 bill with our labeller, as the live job does.
**Stops it coming back.** `even_inputs.py check` compares every input between bills that passed and failed, session by session. It flags these at .16 to .59 and passes the repaired data (largest .11, limit .12). Tests plant a hint and expect it named.
**Rule.** Before using an input that some bills lack, ask which bills lack it. A gap that follows the result is worse than having no input at all.
