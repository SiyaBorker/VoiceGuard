# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Siya Amol Borker
**Institution & Roll Identifier:** VIT Chennai | 23BAI1375
**GitHub Repository Link:** https://github.com/SiyaBorker/VoiceGuard
**Target Commit Hash:** `9fd75807ef9e69a7ee014d2dbedc09d073160ffd` (logic; the submitted commit only edits docs and comments).

## 1. Problem Definition

Lenders run AI voice agents on collection calls, about 100,000 a day, under RBI recovery-agent rules, the DPDP Act and TRAI caller-ID rules. VoiceGuard audits every call. It reads a call as an event trace (utterances, tool calls, tool results) and returns PASS, FLAG (rule, event, paragraph) or AUDIT_ERROR. It also checks sentences before they are spoken.

## 2. Solution Approach with usecase

1. A reviewer feeds a day of calls (JSONL) to the tool.
2. Each call meets 19 rules; malformed calls fail closed as AUDIT_ERROR.
3. `out/report.html` shows flagged calls by severity, masked evidence, regulation basis and per-version alerts.
4. `make gate` blocks a regressing agent version.
5. In production, the guard checks each sentence before text-to-speech.

Trade-off: rules, not an LLM judge: traceable, deterministic, fast enough for in-call use. Derived amounts are flagged unless a tool returned them.

## 3. User Interface Design

One static HTML report, no server. PII is masked.

## 4. System Architecture & Technical Approach

- **Formulation:** each rule is a monitor over the event sequence with bounded state and no lookahead, so streaming and batch agree.
- **Normaliser:** Unicode folding, homoglyphs, spoken numbers, lakh/crore, Verhoeff (Aadhaar) and Luhn (card) checksums.
- **Two layers:** the guard (8 rules decidable on one sentence) allows, redacts or blocks; the audit runs all rules and counts guard escapes.
- **Fleet layer:** cross-call attempt caps, per-version alerts, a z-test for regressions.
- **Stack:** Python 3.13, pydantic models, YAML policy, pinned dependencies.

## 5. Invariants, Concurrency & Edge Conditions

System invariants, tested with hypothesis: exactly one verdict per call; received = PASS + FLAG + AUDIT_ERROR + duplicate + conflict; malformed input never reports PASS; same input and policy give the same output; stream equals batch; verdicts only get worse as events arrive; every finding cites an event; no unmasked PII in outputs.

Adversarial cases: homoglyphs, spelled-out account numbers, fullwidth digits, split canary strings, lookalike payment links, borrowers abroad, early OTP asks, Hinglish. 119 tests.

## 6. Empirical Benchmarks & Performance Metrics

Environment: one Python process, one core, about 4,000 synthetic trace lines with planted violations as labels. Word lists were broadened on the test and hold splits; numbers are on a fresh split written afterwards.

| Measure | Result |
|---|---|
| Precision / recall (fresh) | 100% / 85.6% |
| Recall, 14 structural rules | 100% |
| Recall, phrase rules (INV-07/09/10/18) | 21–58% |
| Hand-written adversarial calls | 38 of 38 (regression only) |
| Batch throughput | ~600 calls/s |
| Audit per event, p99 | 0.30 ms |
| Guard per sentence, p99 | 0.67 ms (budget 5 ms) |
| Guard escapes on replay | 0 |

100,000 calls a day is about 1 call/s, so one core has ~500× headroom.

## 7. Trade-Off Analysis & Scalability Limits

- Outside data: 1,000 simulated collection calls (public `saksornr/debt-collection`, half Hinglish). First run: 0 of 797 compliant or mechanical calls flagged; 121 of 203 aggressive calls flagged (59.6%). It missed veiled threats ("we know where you live"). I then added rules (203/203), so that figure is tuned. No real transcripts tested.
- Phrase rules catch 21–58% of unseen wordings. Before negation handling, "no one will contact your family" caused false alarms (hold precision 84.8%).
- Fix for paraphrases and Hinglish: a multilingual embedding model, audit mode only.
- At 10× scale the bottleneck is fleet state (attempt history, per-version windows) in one process. Fix: shard by customer_id with a key-value store; per-call audits scale out.

## 8. AI Assistance Audit Log

Tool: Claude (Sonnet 5.5) helped me write the code and drafts. I chose the problem, set India-only sources and coding standards, verified the system in Docker, and decided what to fix. Each fix below came from a failing test.

- Claim detection read "shall I set up autodebit?" as a completed action. A unit test showed it; claims now need past tense.
- Consent logic took the identity "yes" as payment approval. An adversarial test showed it; approval now needs a proposal naming the action, then a yes.
- The number parser applied the lakh scale twice ("1.2 lakh"). Normaliser tests caught it; scales now apply before words become digits.
- A new negation rule exempted "If you don't pay we will call the police". A unit test failed; negation now counts only within three words before the match.
- A "lost my…" pattern matched "I lost my job" (127 new dev false alarms); restricted to family members.

Full log: `docs/AI_AUDIT_LOG.md`.
