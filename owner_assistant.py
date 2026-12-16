"""Owner-only decision assistant: deterministic, aggregate inputs; no external model or sends."""
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs
from fastapi import Request
from request_security import bounded_body, token_equal
import analytics
from owner_priorities import priorities

TOPICS = {'overview':'What should I focus on this week?', 'growth':'How can I acquire more customers?', 'retention':'How can I improve subscriber retention?', 'finance':'How is the business performing?', 'operations':'What administrative work needs attention?'}
CHANNELS = ('LinkedIn','Newsletter','Workshop')
DRAFT_TOPICS = {
    'weekly': ('A practical weekly planning routine', 'Choose one concrete outcome for the week. List the next three actions, estimate the time each needs, and reserve a short review at the end of the week.'),
    'career': ('Make your next career step concrete', 'Write down three criteria for your next role, compare two opportunities against them, and choose one action to take this week.'),
    'projects': ('Move a personal project forward', 'Define a small deliverable, break it into three steps, and reserve a short work block for the first step.'),
    'membership': ('Explore personalized development planning', 'A proposed initial planning session would establish your practical goals and preferences. The proposed digital membership would support goal tracking and educational planning between appointments. Availability, scope and pricing require review before launch.'),
}

def facts(a,c):
    r=analytics.report(a,c)
    n=lambda q:a.scalar(c,q)
    return {'as_of':r['as_of'], 'net':r['net'], 'expenses':r['expenses'], 'result':r['operating_result'], 'active':r['current']['simulator']['active'], 'renewing':r['current']['simulator']['renewing'], 'ending':r['current']['simulator']['ending'], 'renewing_value':r['current']['simulator']['renewing_value'], 'test_active':r['current']['stripe_test']['active'], 'new':r['new'], 'spend':r['acquisition_cost'], 'cac':r['cac'],
        'leads':n('SELECT COUNT(*) FROM leads'), 'open_leads':n("SELECT COUNT(*) FROM leads WHERE stage IN ('new','contacted','discovery_booked','discovery_completed','offer_sent')"), 'booked_ever':n("SELECT COUNT(DISTINCT lead_id) FROM lead_events WHERE stage='discovery_booked'"), 'converted_ever':n("SELECT COUNT(DISTINCT lead_id) FROM lead_events WHERE stage='converted'"), 'followups':n('SELECT COUNT(*) FROM tasks WHERE done=0 AND lead_id IS NOT NULL'), 'owner_tasks':n('SELECT COUNT(*) FROM tasks WHERE done=0 AND user_id IS NULL AND lead_id IS NULL'), 'draft_campaigns':n("SELECT COUNT(*) FROM campaigns WHERE status='draft'"), 'queued':n("SELECT COUNT(*) FROM outbox WHERE status='queued'"), 'pending_refunds':r['test']['pending']}

def usd(cents):return f'${cents/100:,.2f}'

def advise(f,topic):
    """Only fixed labels, numeric aggregates and internal links enter output."""
    if topic not in TOPICS:raise ValueError('Unknown topic')
    growth=(f"You have {f['open_leads']} open leads, {f['booked_ever']} leads with a recorded discovery booking and {f['converted_ever']} with a recorded conversion. These are lifetime recorded counts, not a sequential conversion rate.",
        ('Review open leads and eligible follow-ups before increasing acquisition spend.' if f['open_leads'] else 'Draft one educational offer and test a small, measurable referral or outreach experiment. No recorded open leads yet.') + (f" The 30-day blended spend-per-activation proxy is {usd(f['cac'])}; it does not establish causal acquisition cost." if f['cac'] is not None else ' There is not enough recorded spend and activation data for a blended acquisition-cost proxy.'), '/growth')
    retention=(f"{f['active']} simulated subscribers currently have access; {f['ending']} have renewal disabled. {f['test_active']} test-provider subscribers are separate. These counts do not establish historical churn.",
        'Review the cancellation experience and invite optional service feedback through approved channels.' if f['ending'] else 'Review the initial session and first-week experience; measure paid renewals before drawing conclusions about retention.', '/analytics')
    finance=(f"Recorded simulator net sales are {usd(f['net'])}, recorded expenses {usd(f['expenses'])}, and operating result {usd(f['result'])}. Renewal-enabled simulator value is {usd(f['renewing_value'])} per 30-day cycle.",
        'Reconcile expenses and refunds; review the pricing calculator before changing prices. These are synthetic lifetime records, not realized income or a forecast.', '/analytics')
    ops=(f"{f['followups']} open lead tasks, {f['owner_tasks']} unassigned owner tasks, {f['draft_campaigns']} draft campaigns and {f['queued']} queued local messages. Stripe test intake refunds outstanding: {usd(f['pending_refunds'])}.",
        'Review outstanding test refunds before expanding sales.' if f['pending_refunds'] else 'Review pending tasks and campaign drafts; verify consent before any outreach. Nothing is sent by this assistant.', '/operations')
    mapping={'growth':growth,'retention':retention,'finance':finance,'operations':ops}
    if topic=='overview':
        order=['operations','growth','retention','finance'] if f['pending_refunds'] or f['followups'] else ['growth','retention','finance','operations']
    else:order=[topic]
    return [{'topic':k.title(),'evidence':mapping[k][0],'action':mapping[k][1],'url':mapping[k][2]} for k in order]

def draft(topic,channel):
    title,body=DRAFT_TOPICS[topic]
    if channel=='LinkedIn':body=f'{title}.\n\n{body}\n\nWhat small step would you choose this week?'
    elif channel=='Newsletter':body=f'This week: {title}\n\n{body}\n\nTry the exercise and review your progress at the end of the week. Educational planning only.'
    elif channel=='Workshop':body=f'{title} — proposed 30-minute educational workshop\n\n5 min: introduce the objective.\n15 min: {body}\n5 min: choose a next action.\n5 min: questions and practical review.'
    else:raise ValueError('Unknown channel')
    return {'title':title,'body':body,'channel':channel,'topic':topic}

def scenario(subscribers,price,variable,fixed,fee_bps,intakes,intake_price,intake_cost):
    """Monthly hypothetical cash model in cents. No extrapolation of observed records."""
    if not (0<=subscribers<=100000 and 1<=price<=100000 and 0<=variable<=100000 and 0<=fixed<=100000000 and 0<=fee_bps<=10000 and 0<=intakes<=100000 and 0<=intake_price<=1000000 and 0<=intake_cost<=1000000):raise ValueError('Scenario outside allowed range')
    def fee(amount):return (amount*fee_bps+5000)//10000
    recurring=subscribers*price; onboarding=intakes*intake_price
    # Round half-up per transaction, not on blended monthly revenue.
    processing=subscribers*fee(price)+intakes*fee(intake_price)
    expenses=subscribers*variable+intakes*intake_cost+fixed+processing
    contribution=price-variable-fee(price)
    residual=fixed-intakes*(intake_price-intake_cost-fee(intake_price))
    breakeven=(max(0,residual)+contribution-1)//contribution if contribution>0 else None
    return dict(recurring=recurring,onboarding=onboarding,revenue=recurring+onboarding,processing=processing,expenses=expenses,profit=recurring+onboarding-expenses,contribution=contribution,breakeven=breakeven)

DEFAULTS={'subscribers':'100','price':'29','variable':'5','fixed':'500','fee':'3.5','intakes':'10','intake_price':'99','intake_cost':'25'}

def parse_amount(raw,limit):
    # Reject scientific notation, excess decimal precision, NaN, negatives and large inputs.
    import re
    if not re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,2})?',raw):raise ValueError('Invalid decimal')
    val=int(Decimal(raw)*100)
    if val>limit:raise ValueError('Amount outside allowed range')
    return val

def parse_scenario(a,f):
    v={k:f.get(k,'') for k in DEFAULTS}
    try:
        args=[a.integer(v['subscribers'],0,100000),parse_amount(v['price'],100000),parse_amount(v['variable'],100000),parse_amount(v['fixed'],100000000),parse_amount(v['fee'],10000),a.integer(v['intakes'],0,100000),parse_amount(v['intake_price'],1000000),parse_amount(v['intake_cost'],1000000)]
        return v,scenario(*args)
    except (ValueError,InvalidOperation):a.fail(400,'Invalid scenario inputs.')

def register(a):
    def render(req,c,topic='overview',preview=None,values=None,result=None):
        f=facts(a,c)
        priority_rows,priority_total=priorities(f,limit=8)
        return a.page(req,c,'owner_assistant.html',f=f,priority_rows=priority_rows,priority_total=priority_total,topics=TOPICS,topic=topic,advice=advise(f,topic),draft_topics=DRAFT_TOPICS,channels=CHANNELS,preview=preview,values=values or DEFAULTS,result=result)
    @a.app.get('/assistant')
    def view(req:Request,topic:str='overview'):
        with a.db() as c:
            c.execute('BEGIN');a.auth(c,req,'owner')
            if topic not in TOPICS:a.fail(400,'Unknown topic.')
            return render(req,c,topic)
    @a.app.post('/assistant/{action}')
    async def act(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,8192)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),keep_blank_values=True,max_num_fields=20).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(action=='save') as c:
            if action!='save':c.execute('BEGIN')
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF token.')
            if action=='scenario':
                values,result=parse_scenario(a,f);return render(req,c,'finance',values=values,result=result)
            if action not in ('preview','save'):a.fail(404,'Unknown assistant action.')
            topic,channel=f.get('topic'),f.get('channel')
            if topic not in DRAFT_TOPICS or channel not in CHANNELS:a.fail(400,'Invalid draft selection.')
            d=draft(topic,channel)
            if action=='preview':return render(req,c,'growth',preview=d)
            if f.get('confirm')!='yes':a.fail(400,'Confirm saving the reviewed draft.')
            if not a.one(c,'SELECT 1 FROM content_drafts WHERE channel=? AND title=? AND body=?',d['channel'],d['title'],d['body']):
                c.execute('INSERT INTO content_drafts(channel,title,body) VALUES(?,?,?)',(d['channel'],d['title'],d['body']));a.audit(c,u,'assistant_save_draft','local educational draft')
            return a.redirect('/growth','Draft saved locally. Nothing published or sent.')
