"""Read-only business triage from aggregate synthetic records; no automatic actions."""


def priorities(facts, limit=3):
    """Ordered by explicit operational precedence, not estimated financial impact."""
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError('Invalid priority limit.')
    rows = []

    def add(key, title, evidence, action, url, level):
        rows.append(dict(key=key, title=title, evidence=evidence, action=action,
                         url=url, level=level))

    if facts['pending_refunds'] > 0:
        add('refunds', 'Reconcile outstanding test refunds',
            f"${facts['pending_refunds']/100:,.2f} in recorded Stripe test refunds due.",
            'Review test payment records before expanding sales.', '/stripe-intake', 'Review first')
    if facts['followups'] > 0:
        add('followups', 'Review open lead follow-ups',
            f"{facts['followups']} open lead-linked tasks.",
            'Review the internal task list and confirm consent before any outreach.', '/owner?tab=overview#owner-action-queue', 'Next action')
    if facts['ending'] > 0:
        add('renewals', 'Review the renewal-disabled cohort',
            f"{facts['ending']} active simulated members have renewal disabled.",
            'Check the onboarding and cancellation experience; respect cancellation choices.', '/analytics', 'Next action')
    if facts['owner_tasks'] > 0:
        add('owner_tasks', 'Clear internal owner tasks',
            f"{facts['owner_tasks']} open tasks not assigned to a lead or client.",
            'Review the task workspace and choose one achievable action.', '/owner?tab=overview#owner-action-queue', 'Next action')
    if facts['queued'] > 0 or facts['draft_campaigns'] > 0:
        add('campaigns', 'Review queued work and campaign drafts',
            f"{facts['queued']} queued local messages; {facts['draft_campaigns']} draft campaigns.",
            'Check consent and content before approving local simulation work.', '/growth', 'Next action')
    if facts['open_leads'] > 0 and not facts['followups']:
        add('pipeline', 'Review the open pipeline',
            f"{facts['open_leads']} recorded open leads; no open lead-linked tasks.",
            'Choose a suitable internal follow-up task rather than increasing spend automatically.', '/growth', 'Plan next')
    if facts['result'] < 0:
        add('costs', 'Review recorded simulator costs',
            'Recorded simulator expenses exceed net sales to date.',
            'Reconcile the ledger and use the hypothetical pricing scenario.', '/analytics', 'Plan next')
    if not rows:
        add('baseline', 'Review the next business experiment',
            'No outstanding action signals in this aggregate snapshot.',
            'Choose one small, measurable educational offer or onboarding improvement.', '/assistant?topic=growth', 'Plan next')
    return rows[:limit], len(rows)
