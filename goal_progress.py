"""Shared milestone completion; caller owns eligibility and the writer transaction."""
from fastapi import HTTPException


def set_completion(store, uid, gid, ordinal, done, day):
    if type(ordinal) is not int or ordinal < 0 or type(done) is not int or done not in (0, 1):
        raise HTTPException(400, 'Invalid task.')
    row = store.one('progress_owned_step', uid, gid, ordinal)
    if not row:
        if not store.one('progress_owned_goal', uid, gid):
            raise HTTPException(404, 'Goal not found.')
        raise HTTPException(400, 'Invalid task.')
    before = row['done']
    if before == done:
        return False
    result = store.execute('progress_update', done, gid, ordinal, before, uid)
    if result.rowcount != 1:
        raise HTTPException(409, 'Milestone changed; reload and retry.')
    store.execute('progress_event', uid, gid, ordinal, done, day.isoformat())
    return True
