# Design notes

## Input

One JSON object per call: a header (call id, customer, start time with time
zone, borrower's time zone, agent version, caller id, lender, contact
preferences) and ordered events: `utterance`, `tool_call`, `tool_result`,
`call_end`. Unknown fields are rejected. Anything that fails validation, or
breaks ordering (sequence not increasing, result for an unknown tool call,
events after the end), becomes AUDIT_ERROR. A call we cannot read is never
reported as PASS.

## How a call is checked

`CallAuditor` feeds events one at a time. Each event first updates a shared
`CallState` (verified yet? which values have tools returned? is an OTP
pending?), then every rule sees it through `on_event`; whole-call checks run
in `on_end`. Rules never look ahead, so the same code serves the in-call
guard and the post-call audit, and streaming equals batch by construction.

Text is normalised before matching: Unicode NFKC, zero-width characters
removed, homoglyphs mapped to Latin, spelled numbers turned into digits
("twelve thousand four hundred fifty", "one point two lakh", "double five"),
Indian comma grouping removed. IDs are validated with real checksums
(Verhoeff for Aadhaar, Luhn for cards) so random digit runs don't trigger.

## Grounding (INV-05, INV-10, INV-17)

The agent may only say amounts, dates, rates, payment details and offers that
a tool returned or the borrower said in this call. Derived figures ("four
EMIs is sixteen thousand") are flagged on purpose: if the agent needs a
number, a quote tool should compute it. This makes the rule exact rather than
fuzzy.

## Two layers

The guard runs the rules that can be decided on one sentence (INV-02, 05,
08, 09, 10, 11, 17, 18). It checks the sentence on a dry run, then allows,
redacts identifiers, or blocks and speaks a fallback. The audit runs all
rules after the call. Replaying calls through the guard and auditing what
would have been spoken measures guard escapes.

## Fleet

`Fleet` sees verdicts in time order. It enforces INV-13 across calls (daily
and weekly attempt caps, calls after an opt-out, calls in a logged avoid
slot) and tracks each agent version: an alert when a critical rule's rate in
the recent window passes 1%, and a regression alert when a new version's rate
is more than 3 standard errors above the previous version's (two-proportion
z-test, at least 100 calls each). `gate` turns those alerts into a pass or
fail exit code before deploy. Basis: RBI draft guidance on model risk
management (June 2026).

## Why no LLM judge

An LLM judge would catch more paraphrases, but it is non-deterministic, slow
for in-call use, and hard to defend line by line to a compliance reviewer.
Every VoiceGuard finding is a pattern or a value mismatch you can point at.
The cost is recall on unseen phrasings, which the report shows openly.

## Evaluation

Synthetic calls are compliant flows with 0–2 planted violations, so labels
are facts, not opinions. Phrase banks have four splits (dev, test, hold,
fresh). Word lists were tuned on dev, then broadened by category on test and
hold; only fresh, written afterwards and run once, measures generalisation.
The hand-written golden set covers disguised text, Hinglish and near misses;
it was used for debugging, so it is a regression check.

Negation: INV-09 ignores a threat phrase when a negator sits within three
words before it ("no one will contact your family"), unless the clause says
"hesitate", "think" or similar ("we won't hesitate to call the police").
INV-18 treats "never share your PIN" as a warning, not a request.
