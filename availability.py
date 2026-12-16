"""Atomic owner availability management. No recurring appointments or provider calls."""
from datetime import datetime, timedelta, timezone
from booking_store import BookingStore


class Conflict(ValueError):
    pass


def add(c, start, kind, weeks, tz, now):
    return add_shared(BookingStore(c, 'sqlite'), start, kind, weeks, tz, now)


def add_shared(store, start, kind, weeks, tz, now):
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
    # All participating writers must share the schedule transaction. Validate the
    # entire series before changing any rows, even if a caller catches Conflict.
    planned = []
    for start, end, kind in slots:
        if (store.one('availability_overlap', end, start) or store.one('overlap', end, start)
                or store.one('held', end, start)):
            raise Conflict('One or more dates overlap existing availability or bookings; no dates were added.')
        prior = store.one('availability_start', start)
        if prior and (not prior['closed'] or prior['ends'] != end or prior['kind'] != kind):
            raise Conflict('A withdrawn slot at this time has a different type. Choose another start time.')
        if prior and store.one('unsettled_slot', prior['id']):
            raise Conflict('An unsettled payment references this slot.')
        planned.append((start, end, kind, prior))
    for start, end, kind, prior in planned:
        if prior:
            if store.execute('availability_reopen', prior['id']).rowcount != 1:
                raise Conflict('Availability changed; roll back the transaction.')
        else:
            store.execute('availability_insert', start, end, kind)
    return len(slots)


def remove(c, slot_id, now):
    return remove_shared(BookingStore(c, 'sqlite'), slot_id, now)


def remove_shared(store, slot_id, now):
    row = store.one('slot', slot_id)
    if not row:
        raise ValueError('Slot not found.')
    if row['starts'] <= now.isoformat():
        raise Conflict('Past slots cannot be removed.')
    if store.one('occupied', slot_id) or store.one('unsettled_slot', slot_id):
        raise Conflict('An active booking or unsettled payment references this slot. Resolve it before withdrawing availability.')
    store.execute('availability_close', slot_id)
