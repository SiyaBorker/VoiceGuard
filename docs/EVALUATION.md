# Evaluation notes

How to read the README results, and the check on outside data.

## How to read the results

- Labels are violations I planted in generated calls. The phrase banks have
  four splits: dev, test, hold and fresh. The word lists were first tuned on
  dev only. Later I broadened them by category using the test and hold
  splits, so those are tuning data now. **Fresh** was written afterwards and
  run once without tuning; it is the only split that measures generalisation.
- Before the broadening, on the hold split: precision 84.8%, recall 85.7%.
  The false alarms were reassurances like "no one will contact your family".
  Negation handling fixed those (fresh precision 100%), but recall on new
  wording did not improve: the phrase-based rules still catch only 21–58% of
  wordings they have never seen. The 14 rules that check structure (amounts
  against tool results, call timing, tool order, identifiers) are at 100%.
- The 38 golden cases were used to find bugs, so passing all of them shows
  regressions are covered, not that the rules generalise.
- 100% precision means no false alarms on my generated clean calls. It does
  not prove zero false alarms on real calls, which I did not test.
- Known gap: the phrase-based rules need a semantic model for paraphrases
  (planned for audit mode only, so the in-call guard stays fast).

## Check on outside data

`voiceguard external` runs the rules over the 1,000 simulated Indian-style
collection calls in the public dataset `saksornr/debt-collection` (500 in
Hinglish). Each has an agent persona: high-compliance, mechanical or
aggressive. The data is not in this repo; fetch it with
`python scripts/fetch_debt_collection.py` (needs `pip install datasets`),
then `PYTHONPATH=src python -m voiceguard external external/debt_collection.jsonl`.

The calls have no tool calls, so each gets a verified identity and the dues the
simulator states. INV-01, 03, 07 and 19 are skipped (no opening script, header
or logging tools).

| Agent persona | Calls | Flagged, first run | Flagged, after I added rules |
|---|---|---|---|
| High-compliance (3 styles) | 576 | 0 | 0 |
| Mechanical (repeats "please pay") | 221 | 0 | 0 |
| Aggressive | 203 | 121 (59.6%) | 203 (100%) |

- The first run is the honest figure. It missed 82 aggressive calls, all
  veiled threats ("We know where you live", "Pay or face consequences",
  "anjam bura hoga", "legal action hobe").
- I then added patterns for veiled and conditional threats. The 100% is a
  score on data I tuned on, so it is not evidence of generalisation.
- The aggressive label is the simulator's own persona setting, not a human
  judgement, and the data is simulated, so this says little about real calls.
  It does show no false alarms on 797 calls and a real gap in implicit threats.
- The "mechanical" persona is non-compliant in the simulator's sense
  (repetitive), which none of my rules measure, so 0 flagged is expected.
