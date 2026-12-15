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
    if strategy not in STRATEGIES:raise ValueError('Unknown strategy.')
    if minutes is not None and (type(minutes) is not int or not 0<=minutes<=120):raise ValueError('Choose 0–120 available minutes.')
    rows=[]
    for g in planner.goals(c,uid):
        step=next((s for s in g['steps'] if not s['done']),None)
        if not step:continue
        budget=min(g['minutes'],minutes) if minutes is not None else g['minutes']
        rows.append({'id':g['id'],'title':g['title'],'task':step['title'],'due':step['due'],'estimate':step['minutes'],'block':min(budget,step['minutes']),'fits':step['minutes']<=budget,'overdue':step['due']<day.isoformat(),'completed':g['completed'],'total':g['total']})
    keys={'deadline':lambda r:(r['due'],r['estimate'],r['id']), 'fit':lambda r:(not r['fits'],r['due'],r['estimate'],r['id']), 'short':lambda r:(r['estimate'],r['due'],r['id'])}
    return sorted(rows,key=keys[strategy])

def learning(c,uid):
    """Recommend only enabled, unfinished, explicitly mapped built-in curricula.
    Existing unfinished enrollments take priority, then matches to active goals.
    Custom courses remain visible in the catalog but are not automatically classified.
    """
    import courses
    domains={g['domain'] for g in planner.goals(c,uid) if g['completed']<g['total']}
    result=[]
    for key,(title,lessons) in courses.catalog(c).items():
        if not c.execute('SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',(key,)).fetchone():continue
        enrolled=bool(c.execute('SELECT 1 FROM companion_enrollments WHERE user_id=? AND course=?',(uid,key)).fetchone())
        done={r[0] for r in c.execute('SELECT lesson FROM companion_course_progress WHERE user_id=? AND course=?',(uid,key))} if enrolled else set()
        index=next((i for i in range(len(lessons)) if i not in done),None)
        if index is None:continue
        matches=domains & COURSE_MATCHES.get(key,set())
        if not enrolled and not matches:continue
        result.append({'course':key,'title':title,'enrolled':enrolled,'lesson':lessons[index][0],'index':index,'done':len(done),'total':len(lessons),'reason':'Continue a program you started' if enrolled else 'Matches an unfinished goal in your workspace'})
    return sorted(result,key=lambda r:(not r['enrolled'],r['title'],r['course']))

def priority_reply(c,uid,day,minutes,strategy='deadline'):
    rows=choices(c,uid,day,minutes,strategy)
    if not rows:return 'You have no unfinished milestones to compare. Review your completed work or choose a new practical goal.'
    if minutes==0:return 'Your check-in shows no available time today. You can compare upcoming deadlines in the development workspace and choose a later work block.'
    first=rows[0]
    lead=f"If you want to prioritize by {STRATEGIES[strategy].lower()}, start with {first['title']}: {first['task']} (due {first['due']}, about {first['estimate']} minutes total)."
    if first['block']<first['estimate']:lead+=f" You have a {first['block']}-minute block for this goal, so use it to make a start rather than expecting to finish."
    else:lead+=f" The estimate fits your {first['block']}-minute work block."
    if len(rows)>1:
        second=rows[1];lead+=f" Another option is {second['title']}: {second['task']} (about {second['estimate']} minutes total, due {second['due']})."
    return lead+' You can change the comparison rule in My development; the choice is yours.'

def learning_reply(c,uid):
    rows=learning(c,uid)
    if not rows:return 'There is no unfinished matching learning program currently enabled. You can browse the available programs in My development.'
    r=rows[0]
    return f"A useful option is {r['title']}. {r['reason']}. The next unfinished lesson is {r['lesson']}. You can open My development to review the program and choose whether to continue."
