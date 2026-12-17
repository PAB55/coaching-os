"""Client-directed practical roadmap reviews. No clinical or inferred profile data."""
from datetime import date, timedelta
import hashlib
import json
import planner
import memory_store
from booking_store import BookingStore

SCHEMA = '''CREATE TABLE IF NOT EXISTS companion_goal_reviews(
 goal_id INTEGER PRIMARY KEY REFERENCES companion_goals(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id),
 reviewed TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
 decision TEXT NOT NULL CHECK(decision IN ('keep','replan')),
 completed INTEGER NOT NULL, remaining_minutes INTEGER NOT NULL
);'''


def record(c, uid, gid):
    return record_shared(BookingStore(c,'sqlite'),uid,gid)

def record_shared(store,uid,gid):
    return store.one('roadmap_record',uid,gid)


def version(goal, last, day):
    # Stale forms cannot overwrite a later review or changed progress.
    payload=[goal, dict(last) if last else None, day.isoformat()]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def overview(c, uid, day):
    return overview_shared(BookingStore(c,'sqlite'),uid,day)

def overview_shared(store,uid,day):
    out=[]
    for g in planner.goals_shared(store,uid):
        last=record_shared(store,uid,g['id']); anchor=date.fromisoformat(last['reviewed'] if last else g['created'])
        pending=[s for s in g['steps'] if not s['done']]
        due=anchor+timedelta(days=30)
        remaining=sum(s['minutes'] for s in pending)
        out.append(dict(goal=g, last=dict(last) if last else None, review_due=due.isoformat(), due_now=bool(pending and day>=due), overdue=sum(s['due']<day.isoformat() for s in pending), remaining=remaining, token=version(g,last,day)))
    return out


def apply(c,uid,gid,day,token,decision,days=None,minutes=None,blocker=None):
    return apply_shared(BookingStore(c,'sqlite'),uid,gid,day,token,decision,days,minutes,blocker)

def apply_shared(store,uid,gid,day,token,decision,days=None,minutes=None,blocker=None):
    g=planner.lookup_shared(store,uid,gid)
    if not g:raise LookupError('Goal not found.')
    last=record_shared(store,uid,gid)
    if version(g,last,day)!=token:raise RuntimeError('Goal or review date changed. Reload and review again.')
    if decision not in ('keep','replan'):raise ValueError('Choose keep or replan.')
    pending=[s for s in g['steps'] if not s['done']]
    total=sum(s['minutes'] for s in pending)
    if decision=='replan':
        if not pending:raise ValueError('This goal is complete. Create a new goal instead.')
        if days not in planner.WINDOWS or minutes not in planner.BUDGETS or blocker not in planner.BLOCKERS:raise ValueError('Invalid planning choices.')
        if total>days*minutes:raise ValueError('Remaining work exceeds the selected time budget. Choose more days or minutes.')
        cumulative=0
        for s in pending:
            cumulative+=s['minutes']
            offset=max((cumulative+minutes-1)//minutes-1,(cumulative*days+total-1)//total-1)
            if store.execute('roadmap_step',(day+timedelta(days=offset)).isoformat(),gid,s['ordinal'],uid).rowcount!=1:raise RuntimeError('Goal changed. Reload and review again.')
        if store.execute('roadmap_goal',days,minutes,(day+timedelta(days=days-1)).isoformat(),blocker,gid,uid).rowcount!=1:raise RuntimeError('Goal changed. Reload and review again.')
    revision=last['revision'] if last else 0
    if store.execute('roadmap_save',gid,uid,day.isoformat(),revision+1,decision,g['completed'],total,revision).rowcount!=1:
        raise RuntimeError('Review ownership or revision changed. Reload and review again.')
    # Reject outstanding model replies and previously issued conversation tokens.
    memory_store.rotate(store,uid)


def reply(c,uid,day):
    rows=overview(c,uid,day)
    pending=[r for r in rows if r['remaining']]
    if not pending:return 'You have no unfinished goals to review. You can review completed work or create a new practical goal.'
    due=sum(r['due_now'] for r in pending); overdue=sum(r['overdue'] for r in pending)
    return f'You have {len(pending)} unfinished goals, {due} due for a 30-day review, and {overdue} overdue milestones. Would you like to keep your current plan or adjust your time budget and deadlines? Open My development to review each roadmap. I will not change your plan without your confirmation.'
