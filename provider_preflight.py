"""Synthetic-only provider configuration and explicitly authorized connectivity probes.
No database access, customer data, charge creation, or production authorization.
"""
import argparse
import json
import os
import re
import secrets
import time
import httpx
import intelligence
import stripe_intake
import stripe_membership
import delivery

PROVIDERS=('stripe-intake','stripe-membership','ai','email')


def configuration():
    stripe_key=bool(re.fullmatch(r'(?:sk|rk)_test_[A-Za-z0-9]+',os.getenv('STRIPE_TEST_SECRET_KEY','')))
    intake=stripe_intake.enabled()
    membership=stripe_membership.enabled()
    ai_requested=os.getenv('COMPANION_PROVIDER_ENABLED')=='synthetic-only'
    gen_requested=os.getenv('COMPANION_GENERATION_ENABLED')=='synthetic-only'
    email_requested=os.getenv('EMAIL_TEST_MODE')=='resend-sink'
    return {
        'sandbox':os.getenv('APP_ENV','sandbox')=='sandbox',
        'production_ready':False,
        'providers':{
            'stripe-intake':{'requested':intake,'probe_configured':intake and stripe_key,'webhook_secret_configured':os.getenv('STRIPE_TEST_WEBHOOK_SECRET','').startswith('whsec_')},
            'stripe-membership':{'requested':membership,'probe_configured':membership and stripe_key,'webhook_secret_configured':os.getenv('STRIPE_MEMBERSHIP_WEBHOOK_SECRET','').startswith('whsec_'),'portal_configuration_present':bool(re.fullmatch(r'bpc_[A-Za-z0-9]+',os.getenv('STRIPE_TEST_PORTAL_CONFIGURATION','')))},
            'ai':{'requested':ai_requested or gen_requested,'probe_configured':intelligence.enabled()},
            'email':{'requested':email_requested,'probe_configured':delivery.enabled()},
        },
        'note':'Configuration checks are not provider validation. All commercial release gates remain open.'
    }


def probe(provider,authorized=False):
    if provider not in PROVIDERS:raise ValueError('Unknown provider.')
    report=configuration()
    result={'provider':provider,'status':'not_run','production_ready':False,'independent_review_required':True}
    if not authorized or not report['sandbox'] or not report['providers'][provider]['probe_configured']:
        return result|{'reason':'Explicit authorization, sandbox mode and matching test configuration required.'}
    start=time.monotonic()
    try:
        if provider in ('stripe-intake','stripe-membership'):
            adapter=stripe_intake if provider=='stripe-intake' else stripe_membership
            response=adapter.api('GET','balance')
            if not isinstance(response,dict) or response.get('object')!='balance' or response.get('livemode') is not False:raise ValueError('Expected test balance.')
            # Never print account balances, IDs, keys or full provider responses.
            status='test_read_verified'
        elif provider=='ai':
            from companion_eval import goal_fixture,PREFS
            ctx=intelligence.context(goal_fixture('career',1),None,{'available':15,'blocker':'time'},'2026-12-15')
            ctx['preferences']=PREFS
            verdict,answer=intelligence.generate('I have 15 minutes to work on my résumé. What is one practical next step?',ctx)
            status='synthetic_reply_returned' if verdict=='ok' and isinstance(answer,str) and answer.strip() else 'synthetic_reply_not_verified'
        else:
            # Fixed provider test sink; one attempt, no arbitrary recipient or message.
            receipt=delivery.send(secrets.token_hex(16))
            if not isinstance(receipt,str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',receipt):raise ValueError('Unexpected receipt.')
            status='test_sink_accepted'
    except (ValueError,TypeError,KeyError,AttributeError,httpx.HTTPError,OSError):
        status='provider_unverified'
    return result|{'status':status,'elapsed_ms':round((time.monotonic()-start)*1000),'note':'Connectivity evidence only; no checkout, renewal, inbox delivery, safety or commercial launch certification.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe',choices=PROVIDERS)
    parser.add_argument('--authorize-synthetic',action='store_true',help='Explicitly allow one selected synthetic provider probe; may incur provider usage fees.')
    args=parser.parse_args()
    if args.authorize_synthetic and not args.probe:parser.error('Choose exactly one provider probe.')
    result=probe(args.probe,args.authorize_synthetic) if args.probe else configuration()
    print(json.dumps(result,indent=2,sort_keys=True))
    return int(bool(args.probe and result['status'] not in ('test_read_verified','synthetic_reply_returned','test_sink_accepted')))

if __name__=='__main__':raise SystemExit(main())
