# 0.43.0 — owner decision workspace

The existing deterministic owner business assistant now presents an ordered action board from the same aggregate snapshot as its metrics. Operational precedence: outstanding test refunds, open lead-linked tasks, renewal-disabled simulated members, internal tasks, queued work/drafts, open pipeline, negative recorded simulator result. No score, churn prediction, forecast, external model, customer contact, or automatic execution. The first three suggestions are prominent; additional suggestions remain accessible. Links lead to existing internal workflows; no private client details are included in the assistant output.

Responsive layout, touch-sized review links, compact metric cards and spaced forms improve the owner assistant on phones. Existing desktop navigation, role checks, CSRF, provider gates, and production lock are unchanged.

Nine isolated pytest tests passed against the exact priority module and test file. The application integration regression is included but has not been run. Visual browser/mobile validation and full application testing remain required. This is development work under the unchanged 0.43.0 baseline, not a release increment.
