"""Atomic owner availability management. No recurring appointments or provider calls."""
from datetime import datetime, timedelta, timezone


class Conflict(ValueError):
    pass


def add(c, start, kind, weeks, tz, now):
    if kind not in ('session', 'discovery'):
        raise ValueError('Invalid slot kind.')
    if not isinstance(weeks, str) or weeks not in ('1', '4', '8', '12'):
        raise ValueError('Choose 1, 4, 8 or 12 weeks.')
    try:
        naive = datetime.fromisoformat(start)
        if naive.tzinfo or naive.second or naive.microsecond:
            raise ValueError()
        slots = []
        for week in range(int(weeks)):
            local = naive + timedelta(weeks=week)
            first = local.replace(tzinfo=tz, fold=0)
            last = local.replace(tzinfo=tz, fold=1)
            utc = first.astimezone(timezone.utc)
            if first.utcoffset() != last.utcoffset() or utc.astimezone(tz).replace(tzinfo=None) != local or utc <= now:
                raise ValueError()
            end = utc + timedelta(minutes=60 if kind == 'session' else 30)
            slots.append((utc.isoformat(), end.isoformat(), kind))
    except (ValueError, OverflowError):
        raise ValueError('Every date must be an unambiguous future Eastern time.') from None
    # Called inside BEGIN IMMEDIATE. Check the entire batch before inserting anything.
    for start, end, _ in slots:
        if c.execute('SELECT 1 FROM slots WHERE closed=0 AND starts<? AND ends>?', (end, start)).fetchone():
            raise Conflict('One or more dates overlap existing availability; no dates were added.')
    for start, end, kind in slots:
        prior = c.execute('SELECT id,ends,kind,closed FROM slots WHERE starts=?', (start,)).fetchone()
        if prior and (not prior['closed'] or prior['ends'] != end or prior['kind'] != kind):
            raise Conflict('A withdrawn slot at this time has a different type. Choose another start time.')
        if prior:
            c.execute('UPDATE slots SET closed=0 WHERE id=?', (prior['id'],))
        else:
            c.execute('INSERT INTO slots(starts,ends,kind) VALUES(?,?,?)', (start,end,kind))
    return len(slots)


def remove(c, slot_id, now):
    row = c.execute('SELECT starts,ends,closed FROM slots WHERE id=?', (slot_id,)).fetchone()
    if not row:
        raise ValueError('Slot not found.')
    if row['starts'] <= now.isoformat():
        raise Conflict('Past slots cannot be removed.')
    if c.execute("SELECT 1 FROM appointments WHERE slot_id=? AND status!='cancelled'", (slot_id,)).fetchone() or c.execute("SELECT 1 FROM stripe_intake_orders WHERE slot_id=? AND status IN ('pending','booked','refund_due')", (slot_id,)).fetchone():
        raise Conflict('An active booking or unsettled payment references this slot. Resolve it before withdrawing availability.')
    c.execute('UPDATE slots SET closed=1 WHERE id=?', (slot_id,))
