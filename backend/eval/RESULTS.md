# Evaluation results, 5 December 2026 (development column corrected 6 December)

All figures come from `backend/data/eval/synthetic_300.jsonl`: 300 synthetic complaints written for this
project (113 Hinglish, 98 Hindi, 89 English), labelled by the written policy (see
`eval/make_synthetic_300.py`). They are not real complaints. The engine ran **offline**: keyword rules and
the hash embedder, no OpenAI calls. The OpenAI path has not been evaluated yet.

How to read the routing rows: "sent to an office automatically" and its accuracy count only complaints that
have a right office (redirects to other channels excluded); "sent to a person" counts every complaint that waits
for an officer or for the citizen's answer to one question, redirects and emergencies included. The two use
different totals, so they do not add up to 100%.

The set is split by duplicate cluster, so rewordings of one problem never sit on both sides: **211 complaints
for development** and **89 held out for the test**. Development errors were studied and fixed; the test part
was scored once, after all changes, and nothing was changed after seeing it.

**Correction, 6 December (v0.4.1).** The development column first published on 5 December was measured with
stale embeddings: the embedding cache was keyed by text only, but hash-embedder vectors also depend on the keyword
lists, which changed while we fixed mistakes. The kNN vote and duplicate grouping were therefore partly using
vectors from the old lists. The hash embedder is no longer cached (a test guards this), and the development numbers
below are re-measured from scratch. Problem types, priorities and the test column did not change: the test
complaints were first embedded after all changes, and re-scoring them from scratch gives identical numbers.

## Development split (211 complaints)

| Metric | First run | After fixes |
| --- | --- | --- |
| Category accuracy | 88.2% | 98.1% |
| Category macro-F1 | 0.871 | 0.976 |
| First suggested office right | 92.0% | 98.9% |
| Right office among the top three | 95.7% | 100% |
| Sent to an office automatically | 70.6% | 91.4% |
| Accuracy of automatic routing | 97.7% | 98.8% |
| Urgent (P0 or P1) recall | 82.1% | 100% |
| Emergency (P0) recall | 75.0% | 100% |
| Emergency false alarms | 1 | 0 |
| Lane accuracy | 73.9% | 95.3% |
| Duplicate precision | 96.6% | 96.4% |
| Duplicate recall | 63.6% | 92.0% |

What the fixes were (all general, none copied from test sentences):

- Missing words: dead animals, street lamps written in the plural, sewage, land records and measurement,
  health centres, "light ka bill", more ways of saying a wire has snapped or a child is missing.
- Durations: "kal raat se", "a week", "for months", "महीनों से".
- A real bug: "घूस" (bribe) folded into "घुस" (entering), so "पानी घरों में घुस रहा है" was sent away as a
  corruption complaint. Bribes now need a verb next to them ("घूस मांगी").
- "Collapsed" on its own no longer means a building collapse (it fired on "my father collapsed last week").
- Road words alone ("sadak par", "on the road") name a place, not a problem, unless a problem phrase follows.
- A second problem in the same sentence is kept when its own problem phrase follows its word ("paani nahi aa
  raha aur street light kharab"), and problems keep the order the citizen said them.
- The routing gate moved from 0.6 to 0.5: on development (re-measured 6 December) this raises automatic routing
  from 85% to 91% with no new mistakes (the same 2 errors at every threshold from 0.4 to 0.65). Going below 0.5
  adds only 1 more point (92.5%), so we kept the margin for the OpenAI path, whose scores will differ.

## Test split (89 complaints, scored once)

| Metric | Result |
| --- | --- |
| Category accuracy | 89.9% |
| Category macro-F1 | 0.867 |
| First suggested office right | 95.1% |
| Right office among the top three | 97.6% |
| Sent to an office automatically | 90.2% |
| Accuracy of automatic routing | 98.6% |
| Sent to a person | 15.7% |
| Urgent (P0 or P1) recall | 89.7% |
| Emergency (P0) recall | 60.0% (3 of 5) |
| Emergency false alarms | 0 |
| Lane accuracy | 87.6% |
| Duplicate precision | 93.5% |
| Duplicate recall | 80.6% |

## What this means

- The gap between development (98%) and test (90%) category accuracy is the honest measure of how far the
  keyword rules generalise to sentences they were not fixed on.
- **Emergencies are the weak spot of the offline engine.** The two missed test emergencies were "Strong smell
  of gas from the pipeline" (the lists had "gas leak" and "गैस की बदबू", not "smell of gas") and "A child fell
  into an open borewell" (no borewell phrase). With only 5 emergencies in the test part, each one is 20 points.
  Keyword lists will always miss new phrasings; this is why the AI is allowed to flag emergencies the rules
  miss, and checking that is the first thing to do when OpenAI credits arrive.
- Automatic routing is accurate when it happens (98.6%); most remaining errors are suggestions to a person,
  where the right office was in the top three 97.6% of the time.
- Duplicate recall is limited mostly by complaints that wait for review: they join their issue only after an
  officer routes them, which the evaluation does not simulate.
- These are synthetic complaints written by the team, so real accuracy will be lower. The numbers are for
  comparing versions of Arzi, not for claims about the field.

## Known misses to fix in the next round (with a fresh test set)

- "smell of gas", "gas ki smell", "borewell", "fell into" as emergency phrases.
- Duration attached to the wrong problem when two problems share one sentence ("handpump kharab hai aur
  bijli bhi 2 din se nahi").
- Individual cases (pensions, land records) should probably never be grouped into one issue.

Reproduce from `backend/`:

```
python -m eval.make_synthetic_300      # rebuilds the file from the rows in the script
python -m eval.eval data/eval/synthetic_300.jsonl --split dev     # or: make eval
python -m eval.eval data/eval/synthetic_300.jsonl --split test    # or: make eval-test
```
