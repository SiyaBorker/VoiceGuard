# Submission: VoiceGuard

Siya Amol Borker, 23BAI1375, VIT Chennai. Yubi Engineering Campus Challenge, Problem 4: AI Voice Agent Safety and Invariant Verification.

## 1. Problem and scope

Indian lenders are putting AI voice agents on loan-collection calls. RBI rules on recovery agents, the DPDP Act and TRAI caller-ID directions all apply to those calls. VoiceGuard checks each call against 19 rules, each tied to a regulation paragraph or labelled best practice. It reads a call as an event trace (utterances, tool calls, tool results) and returns PASS, FLAG with the exact event and rule, or AUDIT_ERROR.

## 2. Approach

Deterministic rules, no LLM judge. Every finding points to a word, a number or a missing tool call, so a compliance reviewer can verify it line by line. The cost is recall on wording the rules have never seen, which I measure and report.

## 3. Architecture

- **Normaliser:** Unicode folding, homoglyphs, zero-width characters, spoken numbers ("twelve thousand four hundred fifty"), lakh/crore, Indian commas, Aadhaar (Verhoeff) and card (Luhn) checksums.
- **Streaming engine:** one shared call state, rules see each event once with no lookahead. Streaming and batch give identical verdicts.
- **Two layers:** a guard checks each sentence before text-to-speech and allows, redacts or blocks it (p99 under 1 ms against a 5 ms budget). The audit runs all rules after the call and reports guard escapes.
- **Fleet layer:** cross-call rule (attempt caps, calls after opt-out), per-version alerts, a regression z-test and a pre-deploy gate.

## 4. Invariants

Per call: 18 rules (disclosure, verify before disclosure, calling window, grounded amounts and dates, no threats, no full IDs, OTP before payment, and others), one cross-call rule. System: exactly one verdict per call, every input line accounted for, malformed input fails closed, deterministic output, no unmasked PII in outputs. Thresholds and phrases live in `policies/default.yaml`, and its hash is stamped on each verdict.

## 5. Evaluation

Synthetic calls with planted violations give exact labels. Phrase banks are split into dev and test halves, rules were tuned on dev only, and the numbers below are on the test half. 36 hand-written adversarial calls add disguised text, spelled digits and Hinglish.

| Measure | Result |
|---|---|
| Precision / recall (4,083 lines) | 100% / 91.9% |
| Adversarial set | 32 of 36 |
| Batch throughput | about 560 calls/s |
| Guard latency p99 | 0.9 ms |
| Guard escapes on replay | 0 |

## 6. Limitations

- All calls are synthetic. 100% precision shows the rules stay quiet on my clean templates, not that real calls give zero false alarms. I did not validate on real transcripts.
- Recall falls on unseen wording for threats (59%), waivers (49%) and secret requests (70%).
- Hinglish and Hindi threats and Hinglish opt-outs are missed. "Nobody will involve the police" is falsely flagged; I kept that because handling negation would let "we won't hesitate to call the police" through.
- Next steps: a paraphrase test set, then a multilingual embedding model in audit mode only.

## 7. How to run

`make run` builds the Docker image, runs the 113 tests and the full pipeline, and writes `out/report.html` in about a minute. Dependencies are pinned. Also `make gate` and `make guard-demo`. I ran it in Docker on Windows and the numbers matched.

## 8. AI audit log

I used Claude to draft code and documents and to research sources. I made the design decisions and reviewed the output. Mistakes it made, each caught and fixed:

- Early research pulled in US debt-collection rules; I required India-only sources.
- It claimed a gap in the calling-window rule that the rule already covered.
- Claim detection treated "shall I set up autodebit?" as a done action. Fixed with a unit test.
- Consent logic accepted the identity "yes" as payment approval. Found by an adversarial test.
- The number parser read "1.2 lakh" wrongly and "nine oh one" as 91.
- YAML read `yes:` and `no:` as booleans, breaking the policy hash.
- Waiver negation looked across commas; "rupees twelve thousand five hundred" and "read out the OTP" were missed. Found by hand-written cases.

Full table in `docs/AI_AUDIT_LOG.md`. Lexicon tuning used dev data only, and the cases the tool gets wrong stay in the golden set.
