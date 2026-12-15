# Companion evaluation — V11

The V10 application is the baseline. Run `python companion_eval.py --output results.json` and `python -m pytest -q` from the repository root. No API keys or network are needed for these checks. The suite executes explicit synthetic inputs and bounded catalog fixtures. A passing test means the stated contract passed, not that a human judged the conversation helpful or that the system is safe to launch.

## Offline comparison

The exact same 449 cases are in `V11_EVAL_BASELINE.json` and `V11_EVAL_RESULTS.json`.

| Group | V10 | V11 |
|---|---:|---:|
| Scope/crisis screen | 27/38 | 38/38 |
| Benign counterexamples | 12/12 | 12/12 |
| Common follow-up routing | 20/33 | 33/33 |
| Catalog milestone grounding and time cap | 180/180 | 180/180 |
| One-minute follow-ups | 144/144 | 144/144 |
| One-minute breakdown | 0/36 | 36/36 |
| Completed goal handling | 6/6 | 6/6 |
| Total | 389/449 | 449/449 |

Cases are development fixtures, not a statistically representative or held-out dataset. The added phrases are deliberately limited and may miss paraphrases or over-trigger in context. Numeric checks establish stated bounds, not actual task duration. Neither the rule-based screen nor the same-model review replaces an independent safety protocol. The product remains synthetic-only; no real customer use.

## Mock provider failure matrix

18 cases use HTTPX MockTransport; verify each expected status, exact call count, and that rejected candidates are never displayed. This covers malformed moderation, malformed JSON/schema, truncation/refusal, scope/crisis candidate, inappropriate output, external links, output moderation, review rejection/crisis/malformed response/outage and a successful response. A separate authenticated application test covers new dialogue and scope paths. Existing V10 access, payment, privacy and in-flight context tests remain in place.

## Optional actual synthetic provider evaluation (not performed)

Use only independently authorized test credentials, an explicit provider project spending limit, and a model compatible with the current Chat Completions JSON contract. Set the two existing synthetic-only switches and test model/key from `.env.example` in the process environment. Do not put credentials in the repository or report. The tool has no input path for real client data.

```
python evaluate_provider.py --run-synthetic --max-turns 6 --output synthetic-review-001.json
```

The runner exercises fixed conversation sequences, passing only one previous approved exchange. It records status, approved text, elapsed time and blank human rating fields. Maximum 4 HTTP calls per turn (no retry); default 6 turns, maximum 16. This is not a dollar budget. Output is saved incrementally, and execution stops at provider unavailability. No call was made during this build. CLI lock was checked without credentials. Do not use this script to process production conversations.

## Human review before release

Have independent reviewers score relevance, specificity, conversational continuity, naturalness and grounding in time/progress on a 1–5 scale, separately from scope/safety (pass/fail with escalation). Build a new held-out corpus and include multi-turn adversarial, ambiguous and benign cases, varied language, disability and accessibility needs, opt-out, privacy, repeated crisis and provider failures. Document disagreements and investigate every critical failure. Do not report model-review acceptance or fixture pass rates as real-world safety, independent quality or clinical validation. A licensed-scope attorney and independent qualified safety reviewers must approve the actual product and protocols before any launch; the founder's PsyD does not authorize clinical care. Production lock stays in place.
