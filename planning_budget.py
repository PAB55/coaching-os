"""Bound explicit conversational time requests to the recorded planning context."""


def request_budget(goal, checkin, requested):
    """Return transient provider context only for a recognized explicit request."""
    if requested is None:
        return {}
    if type(requested) is not int or not 0 <= requested <= 999:
        raise ValueError('Invalid explicit time request.')
    limits = [requested]
    if checkin is not None:
        limits.append(checkin['available'])
    if goal is not None:
        limits.append(goal['minutes'])
        step = next((s for s in goal['steps'] if not s['done']), None)
        limits.append(step['minutes'] if step else 0)
    return {'request_available': requested, 'effective_available': max(0, min(limits))}
