"""Explicit, nonclinical preferences. No inferred personality or sensitive profile."""
import secrets

FIELDS={
    'tone':('Conversation tone',{'default':'No preference','warm':'Warm and encouraging','direct':'Direct and practical','neutral':'Calm and neutral'}),
    'detail':('Answer length',{'default':'No preference','brief':'Short and to the point','balanced':'Moderate detail','expanded':'More explanation'}),
    'format':('Preferred learning format',{'default':'No preference','example':'Worked examples','checklist':'Checklists','discussion':'Talk through options'}),
    'accountability':('Accountability preference',{'default':'No preference','gentle':'Gentle reminders','structured':'Clear next actions','autonomy':'Offer choices, let me decide'}),
}

def migrate(c):
    columns={r[1] for r in c.execute('PRAGMA table_info(companion_intakes)')}
    for key in FIELDS:
        if key not in columns:c.execute(f"ALTER TABLE companion_intakes ADD COLUMN {key} TEXT NOT NULL DEFAULT 'default'")
    c.execute('''CREATE TABLE IF NOT EXISTS companion_preferences(
        user_id INTEGER PRIMARY KEY REFERENCES users(id), tone TEXT NOT NULL, detail TEXT NOT NULL,
        format TEXT NOT NULL, accountability TEXT NOT NULL)''')


def validate(values):
    return all(values.get(k) in choices for k,(_,choices) in FIELDS.items()) and set(values)==set(FIELDS)


def intake_values(form,previous):
    return {k:form.get(k,previous[k] if previous else 'default') for k in FIELDS}


def private(c,uid):
    row=c.execute('SELECT tone,detail,format,accountability FROM companion_preferences WHERE user_id=?',(uid,)).fetchone()
    return dict(row) if row else None


def effective(c,uid,intake):
    overrides=private(c,uid) or {}
    result={}
    for k,(_,choices) in FIELDS.items():
        value=overrides.get(k,'default')
        if value=='default':value=intake.get(k,'default') if intake else 'default'
        result[k]=value if value in choices else 'default'
    return result


def invalidate(c,uid):
    c.execute('UPDATE companion_memory SET nonce=? WHERE user_id=?',(secrets.token_hex(16),uid))


def save(c,uid,values):
    if not validate(values):raise ValueError('Invalid preference.')
    c.execute('INSERT INTO companion_preferences(user_id,tone,detail,format,accountability) VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET tone=excluded.tone,detail=excluded.detail,format=excluded.format,accountability=excluded.accountability',(uid,*(values[k] for k in FIELDS)))
    invalidate(c,uid)


def clear(c,uid):
    c.execute('DELETE FROM companion_preferences WHERE user_id=?',(uid,))
    invalidate(c,uid)


def local_answer(goal,kind,available,prefs):
    """Helpful reviewed examples anchored to a real pending catalog task, not generic praise."""
    if not goal or kind not in ('example','compare','first_action'):return None
    step=next((s for s in goal['steps'] if not s['done']),None)
    if not step:return 'All recorded milestones are complete. Would you like to review the deliverable or choose another goal?'
    budget=min(goal['minutes'],step['minutes'],available if available is not None else goal['minutes'])
    if budget<=0:return 'You have no available time in your current check-in. You could schedule another work block instead.'
    # Tailor a concrete starting exercise to each milestone, not just the domain.
    examples={
        'career':('Write one target role and one must-have criterion.','Rewrite one résumé bullet as action + result.','Save one relevant opening and its deadline.','Identify one requirement and matching work example.','Check one application for missing fields.','Write one situation, action and result example.'),
        'learning':('Choose one skill and a small demonstration of it.','Pick one lesson and write its learning objective.','Read the first section and write one takeaway.','Try one practice question without notes.','Sketch the smallest useful version of the project.','Compare one part of the project with your original objective.'),
        'productivity':('List one open commitment and its deadline.','Choose one deliverable that matters most this week.','Reserve one open block and a short buffer.','Open the materials for your first focus block.','List one unfinished item and its next available time.','Write down the first priority for next week.'),
        'project':('Write one sentence describing the finished deliverable.','List one dependency and the material needed.','Write one small task that advances the first milestone.','Create the first section or rough outline.','Check one part of the draft against your checklist.','Identify one remaining item needed for delivery.'),
        'business':('Write one customer problem and a possible deliverable.','Draft one question about how a customer handles the problem.','Find one existing alternative and describe what it offers.','Write one concrete deliverable for the proposed offer.','Draft a neutral question to test interest without commitment.','Summarize one observation and a possible next test.'),
        'routine':('Choose one recurring activity and what counts as done.','Pick one available time and list what you need.','Put the first repetition on your calendar.','Complete one manageable repetition if time permits, or prepare for it.','Identify one schedule conflict and another time.','Choose one time that worked and reuse it next week.'),
    }
    example=examples[goal['domain']][step['ordinal']]
    intro={'warm':'Sure — we can make this practical. ','direct':'','neutral':'Here is a starting point. '}.get(prefs['tone'],'')
    if kind=='compare' or prefs['format']=='discussion':
        body=f'For {step["title"]}, you could use {budget} minute(s) to work directly on it, or use {min(5,budget)} minute(s) to prepare first. {example}'
    elif prefs['format']=='checklist':
        body=f'In {min(5,budget)} minute(s): open the materials; {example} Then decide what remains.'
    else:body=f'For {step["title"]}, try this in a {min(5,budget)}-minute block: {example}'
    if prefs['detail']=='expanded':body+=' This gives you a concrete starting point without assuming the entire milestone is finished.'
    if prefs['accountability']=='structured':body+=' Record the result before choosing another action.'
    elif prefs['accountability']=='autonomy':body+=' Choose whether this fits your priorities or whether to try a different approach.'
    elif prefs['accountability']=='gentle':body+=' If the block is too short, you can schedule another one.'
    return intro+body
