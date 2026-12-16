"""Shared development mutations; caller owns authentication, eligibility and transaction."""
from fastapi import HTTPException


def checkin(store, uid, day, available, worked, status, blocker):
    if (type(available) is not int or not 0 <= available <= 120
            or type(worked) is not int or not 0 <= worked <= 240
            or status not in ('planned', 'worked', 'finished')
            or blocker not in ('time', 'clarity', 'resources', 'schedule', 'none')):
        raise HTTPException(400, 'Invalid check-in.')
    store.execute('engagement_checkin', uid, day.isoformat(), available, worked, status, blocker)


def reminders(store, uid, cadence, hour=9, weekday=0):
    if cadence == 'off':
        store.execute('privacy_reminders', uid)
        store.execute('privacy_outbox', uid)
        return
    if (cadence not in ('daily', 'weekly') or type(hour) is not int or not 8 <= hour <= 20
            or type(weekday) is not int or not 0 <= weekday <= 6):
        raise HTTPException(400, 'Invalid reminder preference.')
    store.execute('engagement_reminder', uid, cadence, hour, weekday)


def enroll(store, uid, course):
    if not store.one('engagement_course_enabled', course):
        raise HTTPException(404, 'Course unavailable.')
    return store.execute('engagement_enroll', uid, course).rowcount == 1


def lesson(store, uid, course, ordinal, done, lesson_count):
    if not store.one('engagement_course_enabled', course):
        raise HTTPException(404, 'Course unavailable.')
    if not store.one('engagement_enrolled', uid, course):
        raise HTTPException(403, 'Enroll first.')
    if (type(ordinal) is not int or not 0 <= ordinal < lesson_count
            or type(done) is not int or done not in (0, 1)):
        raise HTTPException(400, 'Invalid completion.')
    key = 'engagement_lesson_add' if done else 'engagement_lesson_remove'
    return store.execute(key, uid, course, ordinal).rowcount == 1
