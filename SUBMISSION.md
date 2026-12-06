# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Siya Amol Borker
**Institution & Roll Identifier:** VIT Chennai | 23BAI1375
**GitHub Repository Link:** https://github.com/SiyaBorker/VoiceGuard
**Target Commit Hash:** the SHA sent to the coordinator in the submission (a file cannot contain its own commit hash). Code commit: `533691a`.

## 1. Problem Definition

Lenders run AI voice agents on loan-collection calls at about 100,000 calls a day. Each call must obey RBI rules on recovery agents, the DPDP Act and TRAI caller-ID rules. VoiceGuard audits every call automatically. It reads a call as an event trace (utterances, tool calls, tool results) and returns PASS, FLAG (rule, event, paragraph) or AUDIT_ERROR. It also checks sentences before they are spoken.

## 2. Solution Approach with usecase

1. A reviewer feeds a day of calls (JSONL) to the tool.
2. Each call meets 19 rules; malformed calls fail closed as AUDIT_ERROR.
3. `out/report.html` shows flagged calls by severity, masked evidence, regulation basis and per-version alerts.
4. `make gate` blocks a new agent version whose violation rates regress.
5. In production, the guard checks each sentence before text-to-speech.

Trade-off: rules, not an LLM judge, so every finding is traceable, deterministic and fast enough for in-call use. Derived amounts are flagged unless a tool returned them, which keeps grounding exact.

## 3. User Interface Design

One static HTML report, inline CSS, no server. PII is masked.

## 4. System Architecture & Technical Approach

- **Formulation:** a call is a sequence of events; each rule is a monitor over that sequence with bounded state and no lookahead, so streaming and batch give identical verdicts.
- **Normaliser:** Unicode folding, homoglyphs, spoken numbers, lakh/crore, Verhoeff (Aadhaar) and Luhn (card) checksums.
- **Two layers:** the guard (8 rules decidable on one sentence) allows, redacts or blocks; the audit runs all rules and counts guard escapes.
- **Fleet layer:** cross-call attempt caps, per-version critical-rate alerts, and a two-proportion z-test for regressions.
- **Stack:** Python 3.13, strict pydantic models, YAML policy, pinned dependencies.

## 5. Invariants, Concurrency & Edge Conditions

System invariants, tested with hypothesis: exactly one verdict per call; received = PASS + FLAG + AUDIT_ERROR + duplicate + conflict; malformed input never reports PASS; same input and policy give the same output; stream equals batch; verdicts only get worse as events arrive; every finding cites an event; no unmasked PII in outputs.

Adversarial cases: homoglyphs, spelled-out account numbers, fullwidth digits, split canary strings, lookalike payment links, borrowers abroad, requested late calls, OTP asked before one was sent, consent to a different question, Hinglish. 113 tests.

## 6. Empirical Benchmarks & Performance Metrics

Environment: one Python process, one core, 4,083 synthetic trace lines with planted violations as labels. Rules were tuned on a dev phrase split; numbers are on the held-out test split.

| Measure | Result |
|---|---|
| Precision / recall | 100% / 91.9% |
| Hand-written adversarial calls | 32 of 36 |
| Batch throughput | ~560 calls/s (~10,000 events/s) |
| Audit per event | p50 0.04 ms, p99 0.34 ms |
| Guard per sentence | p99 0.65–0.91 ms (budget 5 ms) |
| Guard escapes on replay | 0 |

Run on a cloud Linux container and in Docker on a Windows laptop; accuracy matched. 100,000 calls a day is about 1 call/s, so one core has roughly 500× headroom.

## 7. Trade-Off Analysis & Scalability Limits

- All calls are synthetic. 100% precision means the rules stay quiet on my clean templates, not on real calls. No real transcripts tested.
- Recall on unseen wording: threats 59%, waivers 49%, secret requests 70%. Hinglish/Hindi threats and Hinglish opt-outs are missed. "Nobody will involve the police" is falsely flagged because handling negation would let "we won't hesitate to call the police" through.
- At 10× scale the bottleneck is the fleet state (per-customer attempt history and per-version windows) held in one process. Fix: shard by customer_id and keep that state in a key-value store; per-call audits are independent and scale out.

## 8. AI Assistance Audit Log

Tool: Claude (Sonnet 5.5) for research, code and documents; I made the design decisions.

- Claim detection read "shall I set up autodebit?" as a completed action. A unit test showed it; claims now need past tense.
- Consent logic took the identity "yes" as approval of a payment. An adversarial test showed it; approval now needs an agent proposal naming the action, then a yes.
- The number parser read "1.2 lakh" with the scale applied twice, and "nine oh one" as 91. Normaliser tests caught both; scales apply before words become digits.
- Waiver negation looked across commas, so "don't worry, we will waive the fee" passed. A hand-written case found it; negation must now be in the same clause.

Full log: `docs/AI_AUDIT_LOG.md`.
