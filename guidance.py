"""Read-only, nonclinical decision support from explicit goals and published learning content.
No inference of personality, no free-text storage, no external model required.
"""
import planner

STRATEGIES={'deadline':'Earliest deadline','fit':'Finish a task within my time','short':'Smallest remaining milestone'}
COURSE_MATCHES={
    'career-v1':{'career'}, 'weekly-v1':{'productivity','routine'},
    'project-v1':{'project','business','learning'},
}

def choices(c,uid,day,minutes=None,strategy='deadline'):
    return choices_from_goals(planner.goals(c,uid),day,minutes,strategy)

def choices_from_goals(goals,day,minutes=None,strategy='deadline'):
    if strategy not in STRATEGIES:raise ValueError('Unknown strategy.')
    if minutes is not None and (type(minutes) is not int or not 0<=minutes<=120):raise ValueError('Choose 0–120 available minutes.')
    rows=[]
    for g in goals:
        step=next((s for s in g['steps'] if not s['done']),None)
        if not step:continue
        budget=min(g['minutes'],minutes) if minutes is not None else g['minutes']
        rows.append({'id':g['id'],'title':g['title'],'task':step['title'],'due':step['due'],'estimate':step['minutes'],'block':min(budget,step['minutes']),'fits':step['minutes']<=budget,'overdue':step['due']<day.isoformat(),'completed':g['completed'],'total':g['total']})
    keys={'deadline':lambda r:(r['due'],r['estimate'],r['id']), 'fit':lambda r:(not r['fits'],r['due'],r['estimate'],r['id']), 'short':lambda r:(r['estimate'],r['due'],r['id'])}
    return sorted(rows,key=keys[strategy])

def daily_plan(rows, minutes):
    """Allocate one shared daily budget in the selected comparison order.

    None means no confirmed shared budget. Individual options remain alternatives.
    Assign at most one pending milestone per goal, never imply completion.
    """
    if minutes is None:
        return None
    if type(minutes) is not int or not 0 <= minutes <= 120:
        raise ValueError('Choose 0–120 available minutes.')
    remaining=minutes
    blocks=[]
    for row in rows:
        block=min(remaining,row['block'])
        if block<=0:
            continue
        blocks.append(dict(row,allocated=block,estimate_fits=block>=row['estimate']))
        remaining-=block
        if remaining==0:
            break
    return {'available':minutes,'blocks':blocks,'unused':remaining}


def learning(c,uid):
    """Recommend only enabled, unfinished, explicitly mapped built-in curricula.
    Existing unfinished enrollments take priority, then matches to active goals.
    Custom courses remain visible in the catalog but are not automatically classified.
    """
    import courses
    pending=[]
    for g in planner.goals(c,uid):
        step=next((s for s in g['steps'] if not s['done']),None)
        if step:
            pending.append((g,step))
    result=[]
    for key,(title,lessons) in courses.catalog(c).items():
        if not c.execute('SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',(key,)).fetchone():continue
        enrolled=bool(c.execute('SELECT 1 FROM companion_enrollments WHERE user_id=? AND course=?',(uid,key)).fetchone())
        done={r[0] for r in c.execute('SELECT lesson FROM companion_course_progress WHERE user_id=? AND course=?',(uid,key))} if enrolled else set()
        index=next((i for i in range(len(lessons)) if i not in done),None)
        if index is None:continue
        matched=sorted(((g,step) for g,step in pending if g['domain'] in COURSE_MATCHES.get(key,set())),
                       key=lambda pair:(pair[1]['due'],pair[1]['minutes'],pair[0]['id']))
        if not enrolled and not matched:continue
        g,step=matched[0] if matched else (None,None)
        result.append({'course':key,'title':title,'enrolled':enrolled,'lesson':lessons[index][0],'index':index,'done':sum(i in done for i in range(len(lessons))),'total':len(lessons),'reason':'Continue a program you started' if enrolled else 'Matches an unfinished goal in your workspace',
                       'matched_goal':g['title'] if g else None,'matched_task':step['title'] if step else None,'matched_due':step['due'] if step else None})
    return sorted(result,key=lambda r:(not r['enrolled'],r['matched_due'] is None,r['matched_due'] or '',r['title'],r['course']))

def priority_reply(c,uid,day,minutes,strategy='deadline'):
    return priority_reply_from_rows(choices(c,uid,day,minutes,strategy),minutes,strategy)

def priority_reply_from_rows(rows,minutes,strategy='deadline'):
    if not rows:return 'You have no unfinished milestones to compare. Review your completed work or choose a new practical goal.'
    overdue=sum(row['overdue'] for row in rows)
    if minutes==0:
        earliest=min(rows,key=lambda r:(r['due'],r['estimate'],r['id']))
        return (f"Your check-in shows no available time today. Earliest pending deadline: {earliest['title']} — {earliest['task']} (due {earliest['due']}). "
                f"Overdue next milestones: {overdue}. Review the deadlines and choose a later work block; no work is assigned today.")
    first=rows[0]
    lead=f"If you want to prioritize by {STRATEGIES[strategy].lower()}, start with {first['title']}: {first['task']} (due {first['due']}, about {first['estimate']} minutes total)."
    if first['block']<first['estimate']:lead+=f" You have a {first['block']}-minute block for this goal, so use it to make a start rather than expecting to finish."
    else:lead+=f" The estimate fits your {first['block']}-minute work block."
    if len(rows)>1:
        second=rows[1];lead+=f" Another option is {second['title']}: {second['task']} (about {second['estimate']} minutes total, due {second['due']})."
    if overdue:
        lead+=f" Overdue next milestones: {overdue}."
        if not first['overdue']:
            lead+=' This rule puts another goal ahead of overdue work; review that trade-off before choosing.'
    plan=daily_plan(rows,minutes)
    if plan is not None and len(rows)>1:
        parts=[f"{b['title']}: {b['allocated']} minutes ({'estimate fits' if b['estimate_fits'] else 'partial start'})" for b in plan['blocks']]
        lead+=f" One shared {minutes}-minute plan in this order: "+'; '.join(parts)+'.'
        if plan['unused']:
            lead+=f" {plan['unused']} minutes remain unallocated for a buffer or later review."
    elif minutes is None and len(rows)>1:
        lead+=' These are alternative blocks, not a combined daily schedule; enter a check-in to allocate time across goals.'
    return lead+' You can change the comparison rule in My development; the choice is yours.'

def learning_reply(c,uid):
    rows=learning(c,uid)
    if not rows:return 'There is no unfinished matching learning program currently enabled. You can browse the available programs in My development.'
    r=rows[0]
    reply=f"A useful option is {r['title']}. {r['reason']}. The next unfinished lesson is {r['lesson']}."
    if r['matched_goal']:
        reply+=f" It relates to your goal {r['matched_goal']}; the next milestone is {r['matched_task']} (due {r['matched_due']})."
    return reply+' You can open My development to review the program and choose whether to continue.'
