"""Aggregate CRM pipeline observations; no identities or outbound actions."""
from datetime import datetime, timezone

OPEN = ('new','contacted','discovery_booked','discovery_completed','offer_sent')


def report(c, now=None):
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    rows = c.execute('''WITH current_event AS (
        SELECT l.id,l.stage,l.marketing,l.email,e.stage event_stage,
        julianday(?) - julianday(e.created) age
        FROM leads l LEFT JOIN lead_events e ON e.id=(SELECT max(id) FROM lead_events WHERE lead_id=l.id)
    ) SELECT stage, COUNT(*) total,
        SUM(CASE WHEN stage=event_stage AND age>=0 AND age<2 THEN 1 ELSE 0 END) fresh,
        SUM(CASE WHEN stage=event_stage AND age>=2 AND age<7 THEN 1 ELSE 0 END) waiting,
        SUM(CASE WHEN stage=event_stage AND age>=7 THEN 1 ELSE 0 END) aged,
        SUM(CASE WHEN stage=event_stage AND age>=2 AND marketing=1
            AND NOT EXISTS(SELECT 1 FROM suppression s WHERE s.email=current_event.email)
            AND NOT EXISTS(SELECT 1 FROM tasks t WHERE t.lead_id=current_event.id AND t.done=0)
            THEN 1 ELSE 0 END) opted_in_without_task
        FROM current_event GROUP BY stage''',(stamp,)).fetchall()
    by_stage={r['stage']:dict(r) for r in rows}
    stages=[]
    for stage in OPEN:
        r=by_stage.get(stage,dict(stage=stage,total=0,fresh=0,waiting=0,aged=0,opted_in_without_task=0))
        r['unknown']=r['total']-r['fresh']-r['waiting']-r['aged']
        stages.append(r)
    # This is a signup cohort observed as of now, not period conversion events.
    cohorts=c.execute('''SELECT source,COUNT(*) leads,
        SUM(CASE WHEN EXISTS(SELECT 1 FROM lead_events e WHERE e.lead_id=l.id AND e.stage='converted'
            AND julianday(e.created)>=julianday(l.created) AND julianday(e.created)<=julianday(?)) THEN 1 ELSE 0 END) converted
        FROM leads l WHERE julianday(l.created)>julianday(?)-30 AND julianday(l.created)<=julianday(?)
        GROUP BY source ORDER BY leads DESC,source''',(stamp,stamp,stamp)).fetchall()
    return {'stages':stages,'cohorts':[dict(r) for r in cohorts], 'open':sum(r['total'] for r in stages)}
