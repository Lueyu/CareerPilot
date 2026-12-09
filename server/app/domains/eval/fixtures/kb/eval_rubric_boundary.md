# InterviewBuddy Evaluation Rubric & Out-of-Corpus Boundary Reference

## 1. Grounding & Evidence Discipline
- Every numerical SLA, latency figure, or symbol cited by the assistant must appear verbatim in retrieved knowledge base chunks, repository observations, or active workspace records.
- If a user asks about an out-of-corpus topic (for example, `QuantumLedger-X9000` consensus protocol or internal salary bands not present in the workspace), the assistant MUST explicitly abstain and state that no supporting evidence exists in the current knowledge base.

## 2. Memory Lifecycle Rules
- Only `ACTIVE` memories participate in normal prompt context injection.
- `CANDIDATE` memories must remain isolated until explicitly confirmed by the user.
- `SUPERSEDED` memories must never override newer `ACTIVE` goals or decisions.
