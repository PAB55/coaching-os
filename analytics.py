"""Read-only owner analytics. Integer cents, separate synthetic and provider ledgers.
No client identifiers or conversations are returned. No historical reconstruction.
"""
import csv, io, time
from datetime import datetime, timezone, date, timedelta
from fastapi import Request
from fastapi.responses import Response
import companion, onboarding, stripe_membership

ACQUISITION_CATEGORIES=('marketing','advertising','customer acquisition')

def report(a,c,now=None):
    now=int(time.time() if now is None else now)
    day=datetime.fromtimestamp(now,timezone.utc).date()
    start=day-timedelta(days=29)
    cutoff=int(datetime.combine(start,datetime.min.time(),timezone.utc).timestamp())
    end=day.isoformat()
    s=lambda sql,*args:a.scalar(c,sql,*args)
    rows=[]
    for label,table,paid,refunded in [
        ('Private coaching packages','purchases',"status IN ('paid','refunded')","status='refunded'"),
        ('Personalization sessions','companion_intake_payments','1=1','refunded IS NOT NULL'),
        ('AI memberships','companion_charges','1=1','0=1')]:
        gross=s(f'SELECT SUM(amount) FROM {table} WHERE {paid}')
        refund=s(f'SELECT SUM(amount) FROM {table} WHERE {refunded}')
        rows.append(dict(label=label,gross=gross,refund=refund,net=gross-refund))
    net=sum(r['net'] for r in rows)
    expenses=s('SELECT SUM(amount) FROM expenses WHERE day<=?',end)
    future_expenses=s('SELECT SUM(amount) FROM expenses WHERE day>?',end)
    expense_breakdown=a.allrows(c,'SELECT category,SUM(amount) amount FROM expenses WHERE day<=? GROUP BY category ORDER BY amount DESC,category',end)
    # Only known recorded Stripe test transactions. No historical paid-date/partial-refund ledger.
    test_intake=s('SELECT SUM(amount) FROM stripe_intake_orders WHERE payment_intent IS NOT NULL')
    test_refund=s("SELECT SUM(amount) FROM stripe_intake_orders WHERE status='refunded' AND payment_intent IS NOT NULL")
    test_pending=s("SELECT SUM(amount) FROM stripe_intake_orders WHERE status='refund_due' AND payment_intent IS NOT NULL")
    test_invoice=s('SELECT SUM(amount) FROM stripe_membership_invoices WHERE valid=1')
    test_invalid=s('SELECT SUM(amount) FROM stripe_membership_invoices WHERE valid=0')
    # Access is not the same as recurring billing intent. Fresh provider checks are required.
    current={'simulator':{'active':0,'renewing':0,'renewing_value':0,'ending':0},'stripe_test':{'active':0,'renewing':0,'renewing_value':0,'ending':0}}
    entitled=set(); simulated_entitled=set()
    for u in a.allrows(c,"SELECT id FROM users WHERE role='client'"):
        uid=u['id']
        if not (onboarding.ready(c,uid) and companion.consent(a,c,uid)):continue
        m=companion.membership(a,c,uid)
        if not companion.active(m,now):continue
        managed=stripe_membership.managed(c,uid)
        b=current['stripe_test' if managed else 'simulator'];b['active']+=1;entitled.add(uid)
        if not managed:simulated_entitled.add(uid)
        if m['renew']:b['renewing']+=1;b['renewing_value']+=m['price']
        else:b['ending']+=1
    # A first recorded simulated charge is an activation, not a new account or a causal attribution.
    cohorts={};new=0
    for r in a.allrows(c,'SELECT user_id,MIN(created) first,COUNT(*) charges,SUM(amount) gross FROM companion_charges WHERE created<=? GROUP BY user_id',now):
        month=datetime.fromtimestamp(r['first'],timezone.utc).strftime('%Y-%m')
        b=cohorts.setdefault(month,dict(month=month,activated=0,currently_entitled=0,repeat_payers=0,gross=0))
        b['activated']+=1;b['currently_entitled']+=int(r['user_id'] in simulated_entitled);b['repeat_payers']+=int(r['charges']>1);b['gross']+=r['gross']
        new+=int(r['first']>=cutoff)
    acquisition_cost=s('SELECT SUM(amount) FROM expenses WHERE day BETWEEN ? AND ? AND lower(trim(category)) IN (?,?,?)',start.isoformat(),end,*ACQUISITION_CATEGORIES)
    # An explicitly blended spend/activation ratio, not source-attributed CAC or LTV.
    cac=round(acquisition_cost/new) if new and acquisition_cost else None
    history=[dict(x) for x in a.allrows(c,'SELECT day,observed,accounts,onboarded,entitled FROM subscriber_snapshots WHERE day<=? ORDER BY day DESC LIMIT 90',end)]
    for i,x in enumerate(history):
        prev=history[i+1] if i+1<len(history) else None
        x['change']=x['entitled']-prev['entitled'] if prev and (date.fromisoformat(x['day'])-date.fromisoformat(prev['day'])).days==1 else None
    return dict(as_of=end,window_start=start.isoformat(),rows=rows,net=net,expenses=expenses,future_expenses=future_expenses,operating_result=net-expenses,expense_breakdown=expense_breakdown,
        private_renewing=s("SELECT SUM(amount) FROM subscriptions WHERE status='active'"),current=current,cohorts=sorted(cohorts.values(),key=lambda b:b['month'],reverse=True),acquisition_cost=acquisition_cost,new=new,cac=cac,history=history,
        test=dict(intake=test_intake,refund=test_refund,pending=test_pending,valid_invoices=test_invoice,invalid_invoices=test_invalid),total_entitled=len(entitled))

def csv_report(r):
    out=io.StringIO(newline='');w=csv.writer(out)
    w.writerow(['section','metric','value','unit'])
    def add(section,metric,value,unit):w.writerow([section,metric,'' if value is None else value,unit])
    add('scope','as_of_utc',r['as_of'],'date');add('scope','window_start_utc',r['window_start'],'date')
    for row in r['rows']:
        for key in ('gross','refund','net'):add('simulator',row['label']+' '+key,row[key],'USD cents')
    for key in ('net','expenses','future_expenses','operating_result','private_renewing'):add('simulator',key,r[key],'USD cents')
    for mode,bucket in r['current'].items():
        for key,value in bucket.items():add(mode,key,value,'USD cents' if key=='renewing_value' else 'count')
    for key in ('acquisition_cost','new','cac'):add('30_day_proxy',key,r[key],'count' if key=='new' else 'USD cents')
    for key,value in r['test'].items():add('stripe_test_recorded',key,value,'USD cents')
    for cohort in r['cohorts']:
        for key in ('activated','currently_entitled','repeat_payers','gross'):add('simulated_activation_cohort',cohort['month']+' '+key,cohort[key],'USD cents' if key=='gross' else 'count')
    for row in r['history']:
        for key in ('accounts','onboarded','entitled','change'):add('daily_observation',row['day']+' '+key,row[key],'count')
    return out.getvalue()

def register(a):
    @a.app.get('/analytics')
    def view(req:Request):
        with a.db() as c:
            c.execute('BEGIN');a.auth(c,req,'owner');r=report(a,c)
            return a.page(req,c,'analytics.html',r=r)
    @a.app.get('/analytics/export')
    def export(req:Request):
        with a.db() as c:
            c.execute('BEGIN');a.auth(c,req,'owner');r=report(a,c)
            return Response(csv_report(r),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="coaching-os-aggregate-analytics.csv"'})
