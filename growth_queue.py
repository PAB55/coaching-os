"""Owner-reviewed internal lead follow-up queue. No communications or billing effects."""
import hashlib
import json
from datetime import datetime, timezone, timedelta

SCHEMA = '''CREATE TABLE IF NOT EXISTS growth_review_tasks(
    event_id INTEGER PRIMARY KEY REFERENCES lead_events(id),
    task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id)
);'''
STAGES = {'new': 'Review new inquiry', 'contacted': 'Review previous contact',
          'discovery_completed': 'Review discovery next steps', 'offer_sent': 'Review outstanding offer'}
LIMIT = 25


def preview(c, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=2)).isoformat()
    rows = c.execute('''SELECT l.id, l.source, l.stage, e.id event_id, e.created
        FROM leads l JOIN lead_events e ON e.id=(SELECT max(id) FROM lead_events WHERE lead_id=l.id)
        WHERE l.stage IN ('new','contacted','discovery_completed','offer_sent')
        AND e.stage=l.stage AND datetime(e.created)<=datetime(?)
        AND l.marketing=1 AND NOT EXISTS(SELECT 1 FROM suppression s WHERE s.email=l.email)
        AND NOT EXISTS(SELECT 1 FROM tasks t WHERE t.lead_id=l.id AND t.done=0)
        AND NOT EXISTS(SELECT 1 FROM growth_review_tasks g WHERE g.event_id=e.id)
        ORDER BY datetime(e.created), e.id LIMIT ?''', (cutoff,LIMIT)).fetchall()
    records = [dict(r) for r in rows]
    # Bind confirmation to exact current eligible stage-event set; never trust posted IDs.
    revision = hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest()
    return {'rows':records,'revision':revision}


def confirm(c, revision, now=None):
    view = preview(c,now)
    if revision != view['revision']:
        raise ValueError('The review queue changed. Refresh and review the current selection.')
    for r in view['rows']:
        task = c.execute('INSERT INTO tasks(lead_id,title) VALUES(?,?)',
                         (r['id'],STAGES[r['stage']]+' — confirm permitted next action')).lastrowid
        c.execute('INSERT INTO growth_review_tasks VALUES(?,?)',(r['event_id'],task))
        # Suppress the legacy once-per-lead worker task after explicit review.
        c.execute('INSERT OR IGNORE INTO reminder_runs(event_key) VALUES(?)',(f"lead_followup:{r['id']}",))
    return len(view['rows'])
