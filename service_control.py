"""Persistent emergency chat pause for the synthetic service.
Does not authorize production, cancel subscriptions, or replace an incident plan.
"""
import secrets

KEY='companion_chat_control'


def state(c):
    row=c.execute('SELECT value FROM settings WHERE key=?',(KEY,)).fetchone()
    # Missing setting is the pre-V25 default; malformed state fails closed.
    if row is None:return ('running','initial')
    value=row[0].split(':',1)
    if len(value)!=2 or value[0] not in ('running','paused') or not value[1]:return ('paused','invalid')
    return tuple(value)


def paused(c):return state(c)[0]!='running'


def change(a,c,actor,target,expected):
    current,revision=state(c)
    if target not in ('running','paused') or target==current or expected!=revision:
        raise ValueError('Service state changed or invalid transition. Reload readiness.')
    new=secrets.token_hex(24)
    a.setval(c,KEY,target+':'+new)
    # Rotate all existing conversation tokens without erasing user-owned goal memory.
    c.execute('UPDATE companion_memory SET nonce=lower(hex(randomblob(24)))')
    a.audit(c,actor,'companion_chat_'+target,'service')
    return new
