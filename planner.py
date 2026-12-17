"""Reviewed, deterministic project planning. Only enumerated preferences are stored.
No raw prompt or unreviewed model-generated advice is persisted or displayed.
"""
from datetime import date, timedelta

# Catalog tasks have realistic completion criteria and estimated minutes.
CATALOG={
 'career':('Career search', [('Choose a target role and write three job criteria',25),('Update résumé with three measurable accomplishments',45),('Find five relevant openings and save their deadlines',30),('Tailor one application to the role requirements',45),('Submit two applications and record follow-up dates',40),('Prepare three examples of past work for interviews',40)]),
 'learning':('Learn a new skill',[('Choose a skill and define a measurable deliverable',20),('Select one learning resource and make a study outline',30),('Complete the first lesson and write a summary',40),('Practice with a small exercise without notes',30),('Build a small project using the new skill',60),('Review the project against the original deliverable',30)]),
 'productivity':('Organize a workweek',[('List open commitments and deadlines',20),('Choose the three highest-priority deliverables',15),('Block focus time and leave buffer for interruptions',20),('Complete the first focus block and record the result',30),('Review outstanding items and reschedule unfinished work',20),('Prepare a short plan for the next workweek',20)]),
 'project':('Complete a personal project',[('Define a concrete deliverable and completion checklist',25),('List dependencies, materials and milestones',30),('Break the first milestone into small tasks',20),('Complete a first draft or prototype',60),('Review the draft against the checklist and revise it',45),('Finish the deliverable and document remaining work',30)]),
 'business':('Launch a business project',[('Define one customer problem and a proposed deliverable',30),('List five possible customer interview questions',25),('Compare three existing alternatives using public information',40),('Draft a simple offer and outline its deliverables',45),('Prepare a small nonbinding test of customer interest',40),('Summarize feedback and choose the next experiment',30)]),
 'routine':('Build an everyday routine',[('Choose a practical recurring activity and a completion rule',15),('Choose a time and prepare the required materials',15),('Schedule the first three repetitions',15),('Complete one repetition and record completion',20),('Review schedule conflicts and adjust the next repetition',15),('Plan the next week using the schedule that worked',20)]),
}
WINDOWS=(7,14,30)
BUDGETS=(15,30,60)
BLOCKERS={'time':'Reduce the next work block to a smaller portion; move any unfinished portion to a later block.','clarity':'Read the completion criterion, then write a three-item checklist before starting.','resources':'List the missing materials or information and identify one source to obtain them.','schedule':'Pick a different available time block and reserve a buffer.','none':'Keep the next work block small and check it off only when the task is complete.'}

def make_plan(c,uid,domain,days,minutes,today):
    from booking_store import BookingStore
    return make_plan_shared(BookingStore(c,'sqlite'),uid,domain,days,minutes,today)


def make_plan_shared(store,uid,domain,days,minutes,today):
    if domain not in CATALOG or days not in WINDOWS or minutes not in BUDGETS:raise ValueError('Invalid planning choices.')
    if store.one('goal_count',uid)['n']>=10:raise ValueError('Limit of ten goals; delete one before creating another.')
    # Allocate task due dates according to estimated work, not arbitrary difficulty scoring.
    steps=CATALOG[domain][1]; total=sum(m for _,m in steps)
    if total>days*minutes:raise ValueError('This plan exceeds the available time. Choose more days or minutes per day.')
    gid=store.insert_id('goal_insert',uid,domain,days,minutes,today.isoformat(),(today+timedelta(days=days-1)).isoformat(),'none')
    cumulative=0
    for i,(_,m) in enumerate(steps):
        cumulative+=m
        offset=max((cumulative+minutes-1)//minutes-1, (cumulative*days+total-1)//total-1)
        due=(today+timedelta(days=offset)).isoformat()
        store.execute('goal_step',gid,i,due)
    return gid

def _goal_read_models(rows):
    """One owner-scoped query supplies every goal and milestone in a read snapshot."""
    result={}
    for row in rows:
        ordinal=row['step_ordinal']
        if row['id'] not in result:
            d={k:v for k,v in row.items() if k not in ('step_ordinal','step_due','step_done')}
            d['title']=CATALOG[d['domain']][0];d['steps']=[]
            result[row['id']]=d
        d=result[row['id']]
        if ordinal is not None:
            title,minutes=CATALOG[d['domain']][1][ordinal]
            d['steps'].append({'ordinal':ordinal,'due':row['step_due'],'done':row['step_done'],'title':title,'minutes':minutes})
    for d in result.values():
        d['completed']=sum(s['done'] for s in d['steps']);d['total']=len(d['steps'])
        if not d['total']:raise ValueError('Goal has no recorded milestones.')
        d['percent']=round(100*d['completed']/d['total'])
    return list(result.values())


def goals_shared(store,uid):
    return _goal_read_models(store.rows('goal_list',uid))


def goals(c,uid):
    from booking_store import BookingStore
    return goals_shared(BookingStore(c,'sqlite'),uid)


def lookup_shared(store,uid,gid):
    if type(gid) is not int:return None
    rows=_goal_read_models(store.rows('goal_detail',uid,gid))
    return rows[0] if rows else None


def lookup(c,uid,gid):
    from booking_store import BookingStore
    return lookup_shared(BookingStore(c,'sqlite'),uid,gid)


def contextual_reply(goal,intent,today,available=None):
    if not goal:return 'Create a goal from the planning workspace and select it in chat. I can then help you choose the next task, review progress, or organize your week.'
    pending=[s for s in goal['steps'] if not s['done']]
    prefix=f"{goal['title']}: {goal['completed']} of {goal['total']} milestones complete ({goal['percent']}%). "
    if not pending:return prefix+'You completed every milestone. Review the deliverable and create a new goal if you want to continue.'
    s=pending[0];work=min(s['minutes'],goal['minutes']); next_step=f"Next: {s['title']} (about {s['minutes']} min total, due {s['due']})."
    if available is None:
        next_step+=f" Start with a {work}-minute block."
    elif available<=0:
        next_step+=' Your check-in shows no available time today; defer the work block.'
    else:
        next_step+=f" Start with a {min(work,available)}-minute block based on your check-in."
    if s['due']<today.isoformat():next_step+=' This milestone is overdue; review available time and avoid trying to catch up in one sitting.'
    if intent=='week':
        cutoff=(today+timedelta(days=6)).isoformat();upcoming=[x for x in pending if x['due']<=cutoff];
        if not upcoming:return prefix+'No milestones are due in the next seven days. '+next_step
        return prefix+'Next seven days (including overdue work): '+'; '.join(f"{x['title']} — {x['due']} ({x['minutes']} min)" for x in upcoming)+'. Total estimated work: '+str(sum(x['minutes'] for x in upcoming))+' minutes. '+next_step
    if intent=='stuck':return prefix+(BLOCKERS[goal['blocker']]+' ' if available is None or available>0 else '')+next_step
    if intent=='progress':return prefix+f"Remaining estimated work: {sum(x['minutes'] for x in pending)} minutes. Target date: {goal['due']}. "+next_step
    return prefix+next_step+' Mark the milestone complete only after you finish it, then ask for the next step.'

def checked_reply(goal,intent,today,checkin):
    """Apply today's check-in without losing deadlines or completion state."""
    if checkin is None or not goal:
        return contextual_reply(goal,intent,today)
    available=checkin['available']
    pending=[s for s in goal['steps'] if not s['done']]
    if not pending or intent not in ('next','stuck'):
        return contextual_reply(goal,intent,today,available=available)
    step=pending[0]
    budget=min(available,goal['minutes'],step['minutes'])
    prefix=f"{goal['title']}: {goal['completed']} of {goal['total']} milestones complete."
    if budget<=0:
        return contextual_reply(goal,intent,today,available=0)
    answer=f"{prefix} Next: {step['title']} (due {step['due']}). Reserve {budget} minutes today, based on your check-in. "+BLOCKERS[checkin['blocker']]
    if step['due']<today.isoformat():
        answer+=' This milestone is overdue; review available time and avoid trying to catch up in one sitting.'
    return answer


def intent(text):
    import re
    t=text.casefold()
    if re.search(r'\b(stuck|blocked|obstacle|behind|not enough time)\b',t):return 'stuck'
    if re.search(r'\b(week|weekly|seven days|schedule|calendar)\b',t):return 'week'
    if re.search(r'\b(progress|review|status|how am i doing)\b',t):return 'progress'
    if re.search(r'\b(next|today|continue|start|priority|plan|task|goal|milestone|focus)\b',t):return 'next'
    return None
