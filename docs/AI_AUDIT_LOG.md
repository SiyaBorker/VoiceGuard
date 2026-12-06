# AI assistance log

I used Claude as a pair programmer and research assistant. I made the design
decisions; Claude drafted code and documents, which I reviewed. This log
records where it was wrong and how each mistake was caught.

| # | What the AI got wrong | How it was caught | Fix |
|---|---|---|---|
| 1 | Early research pulled in US debt-collection rules (FDCPA-style call caps) for an Indian product. | I asked for India-only sources. | Every rule now cites RBI, DPDP or TRAI, or is labelled best practice. |
| 2 | Claimed INV-03 had a gap for borrowers who ask to be called late, but the rule already allowed logged requests. | I checked the rule row against the claim. | The AI corrected itself; no change was needed. Logged avoid-times were added as a real refinement. |
| 3 | First INV-06 patterns treated "shall I set up autodebit?" as a claim that it was done. | Unit test on a question. | Claims now need past tense ("I have", "has been set up"). |
| 4 | INV-04 accepted the identity "yes" as consent to a payment. | Adversarial test. | Consent needs an agent proposal naming the action, then a yes. |
| 5 | Normaliser read "1.2 lakh" as 1.2 crore (scaled twice) and "nine oh one" as 91. | Normaliser tests. | Scales are applied before words become digits; "oh" and "zero" keep their place. |
| 6 | YAML keys `yes:` and `no:` parsed as booleans, breaking the policy hash. | Determinism test. | Renamed to `affirm` and `deny`. |
| 7 | Waiver negation looked 40 characters back across commas, so "don't worry, we will waive the fee" passed. | Hand-written golden case. | Negation must be in the same clause. |
| 8 | "rupees twelve thousand five hundred" was never checked as money; "read out the OTP" was not seen as an OTP ask. | Hand-written golden cases. | Added "rupees" before a number, and "out" in the OTP pattern. |
| 9 | While broadening the word lists, the AI's first negation rule exempted "If you don't pay we will call the police" (the negator was five words away). | An existing unit test failed. | Negation now counts only within three words before the match. |
| 10 | "No one" and "one time password" became "no 1" and "1 time password" in the normaliser, so the new patterns missed them. | Holdout run showed a false alarm and a miss. | Patterns accept both forms. |
| 11 | A new "lost my..." sensitive-event pattern also matched "I lost my job", turning hardship into a bereavement. | Dev false alarms jumped by 127. | Restricted to family members. |
| 12 | Its first "pressure" pattern treated "Shall I process a payment now?" as pressure. | Same dev check. | Needs "needs / must / should" wording. |
| 13 | In the outside-data check, my first harness gave the dues lookup its due date as text ("5th January"), so 30% of compliant calls were flagged for an "ungrounded date". | Reading the flagged lines showed they matched the stated dues. | Harness now converts the date to the same form the rule extracts. No rule changed. |
| 14 | The same check showed INV-07 (needs a logging tool) fires on every opt-out in data that has no tools. | Same reading. | INV-07 is excluded from the outside-data comparison and said so. |

Practices that kept this honest:

- After broadening the word lists on 6 Dec, the test and hold splits became
  tuning data. A fresh split, run once untuned, gives the reported numbers.
- Golden-set cases the tool gets wrong stay in the set.
- No LLM is used to judge calls, so results are deterministic and auditable.
