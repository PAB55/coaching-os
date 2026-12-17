"""Local, synthetic-only read-only MCP rehearsal; no OAuth or external host authorization."""
import json, time
from datetime import datetime
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse, Response
from request_security import bounded_body, token_equal
from connector_protocol import decode, valid_id, MAX_BYTES
import planner, guidance, connector_store
from booking_store import BookingStore
from database_runtime import sqlite_scope

SCHEMA='''CREATE TABLE IF NOT EXISTS companion_connector_tokens(
 user_id INTEGER NOT NULL REFERENCES users(id), platform TEXT NOT NULL CHECK(platform IN ('claude','chatgpt')),
 digest TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL, appointment_id INTEGER NOT NULL REFERENCES appointments(id),
 revision INTEGER NOT NULL, service_revision TEXT NOT NULL, PRIMARY KEY(user_id,platform)
);'''
PLATFORMS=connector_store.PLATFORMS
VERSION='2025-11-25' # deliberate compatibility rehearsal, not latest MCP certification
TTL=connector_store.TTL
DISCLOSURE='Synthetic Coaching OS planning data only. AI software, not a human or healthcare provider. Do not use for clinical, crisis or relationship advice. For immediate danger call 911; US crisis support: call or text 988.'
TOOLS=[
 {'name':'get_my_plan','description':'Read your current practical goals and progress. No clinical data.','inputSchema':{'type':'object','properties':{},'additionalProperties':False}},
 {'name':'compare_my_priorities','description':'Compare unfinished practical goals by deadline, time fit, or smallest task.','inputSchema':{'type':'object','properties':{'minutes':{'type':'integer','minimum':0,'maximum':120},'strategy':{'type':'string','enum':['deadline','fit','short']}},'additionalProperties':False}},
 {'name':'get_my_next_step','description':'Read a next-step plan for one of your own goal IDs.','inputSchema':{'type':'object','properties':{'goal_id':{'type':'integer','minimum':1},'intent':{'type':'string','enum':['next','week','progress','stuck']}},'required':['goal_id'],'additionalProperties':False}},
]
for tool in TOOLS:tool['annotations']={'readOnlyHint':True,'destructiveHint':False,'openWorldHint':False,'idempotentHint':True}

def revoke(c,uid):
    BookingStore(c,'sqlite').execute('privacy_connector',uid)

def eligible(a,c,u,now):
    return bool(u and connector_store.binding(BookingStore(c,'sqlite'),u['id'],now,*connector_store.billing_configuration()))

def issue(a,c,u,platform,now):
    return connector_store.issue_shared(BookingStore(c,'sqlite'),u['id'],platform,now,*connector_store.billing_configuration())

def principal(a,c,req,now):
    headers=req.headers.getlist('authorization')
    if len(headers)!=1 or not headers[0].startswith('Bearer '):raise HTTPException(401,'Connector access required.',headers={'WWW-Authenticate':'Bearer'})
    return connector_store.principal_shared(BookingStore(c,'sqlite'),headers[0][7:],now,*connector_store.billing_configuration())

def tool_call(a,c,uid,name,args):
    return tool_call_shared(BookingStore(c,'sqlite'),uid,name,args,datetime.now(a.TZ).date())

def tool_call_shared(store,uid,name,args,today):
    if type(args) is not dict:raise ValueError('Invalid arguments.')
    if name=='get_my_plan' and not args:
        return {'goals':[{k:g[k] for k in ('id','title','due','minutes','completed','total','steps')} for g in planner.goals_shared(store,uid)]}
    if name=='compare_my_priorities' and set(args)<={'minutes','strategy'}:
        minutes=args.get('minutes');strategy=args.get('strategy','deadline')
        if type(strategy) is not str or strategy not in guidance.STRATEGIES or ('minutes' in args and (type(minutes) is not int or not 0<=minutes<=120)):raise ValueError('Invalid comparison choices.')
        rows=guidance.choices_from_goals(planner.goals_shared(store,uid),today,minutes,strategy)
        return {'options':rows,'suggestion':guidance.priority_reply_from_rows(rows,minutes,strategy)}
    if name=='get_my_next_step' and set(args)<={'goal_id','intent'}:
        gid=args.get('goal_id');intent=args.get('intent','next')
        if type(gid) is not int or not 1<=gid<=2**63-1 or type(intent) is not str or intent not in ('next','week','progress','stuck'):raise ValueError('Invalid goal or intent.')
        g=planner.lookup_shared(store,uid,gid)
        if not g:raise ValueError('Goal not available.')
        return {'guidance':planner.contextual_reply(g,intent,today)}
    raise ValueError('Unknown tool or invalid arguments.')

def rpc_error(i,code,msg):return {'jsonrpc':'2.0','id':i,'error':{'code':code,'message':msg}}
def rpc(a,c,uid,b):
    if type(b) is not dict or b.get('jsonrpc')!='2.0' or type(b.get('method')) is not str:return rpc_error(None,-32600,'Invalid request.')
    i=b.get('id');method=b['method'];p=b.get('params',{})
    if type(p) is not dict:return rpc_error(None,-32600,'Invalid request.')
    if 'id' not in b:
        return None if method=='notifications/initialized' else rpc_error(None,-32600,'Request ID required.')
    if not valid_id(i):return rpc_error(None,-32600,'Invalid request.')
    if method=='initialize':result={'protocolVersion':VERSION,'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'coaching-os-local','version':'0.30.0'},'instructions':DISCLOSURE}
    elif method=='ping':result={}
    elif method=='tools/list':result={'tools':TOOLS}
    elif method=='tools/call':
        try:
            data=tool_call(a,c,uid,p.get('name'),p.get('arguments',{}));data['disclosure']=DISCLOSURE
            result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data,'isError':False}
        except ValueError as e:result={'content':[{'type':'text','text':str(e)}],'isError':True}
    else:return rpc_error(i,-32601,'Method not found.')
    return {'jsonrpc':'2.0','id':i,'result':result}

def register(a):
    @a.app.get('/connectors')
    def settings(req:Request):
        with sqlite_scope(a.DB,'snapshot') as c:
            u=a.auth(c,req,'client');now=int(time.time())
            return a.page(req,c,'connectors.html',eligible=eligible(a,c,u,now),platforms=PLATFORMS,links=connector_store.links(BookingStore(c,'sqlite'),u['id'],now),issued=None)
    @a.app.post('/connectors/{action}')
    async def manage(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if req.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':a.fail(415,'Invalid form.')
        from urllib.parse import parse_qs
        try:f={k:v[-1] for k,v in parse_qs((await bounded_body(req,4096)).decode(),keep_blank_values=True,max_num_fields=6).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req,'client');now=int(time.time());platform=f.get('platform','')
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if platform not in PLATFORMS:a.fail(400,'Invalid platform.')
            if action=='revoke':
                connector_store.revoke_platform(BookingStore(c,'sqlite'),u['id'],platform);return a.redirect('/connectors')
            if action!='issue':a.fail(404,'Unknown action.')
            import security
            if not security.rate(a,c,u['id']):return Response(status_code=429)
            if f.get('agree')!='yes' or len(f.get('password',''))>128 or not a.verify(f.get('password',''),u['password']):return Response(status_code=403)
            m=a.one(c,'SELECT active FROM mfa WHERE user_id=?',u['id'])
            if m and m['active'] and not security.check(a,c,u['id'],f.get('code','')):return Response(status_code=403)
            raw=issue(a,c,u,platform,now)
            return a.page(req,c,'connectors.html',eligible=True,platforms=PLATFORMS,links=connector_store.links(BookingStore(c,'sqlite'),u['id'],now),issued=raw)
    @a.app.post('/mcp')
    async def endpoint(req:Request):
        # No browser-origin requests; no cookie authentication; local peer guard in app.
        if req.headers.getlist('origin'):a.fail(403,'Browser origins not supported.')
        if req.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':a.fail(415,'JSON required.')
        try:b=decode(await bounded_body(req,MAX_BYTES))
        except (ValueError,UnicodeError,RecursionError):return JSONResponse(rpc_error(None,-32700,'Invalid JSON.'),400)
        with a.db(True) as c: # consistent authorization + data snapshot; no provider call
            uid=principal(a,c,req,int(time.time()))
            result=rpc(a,c,uid,b)
        return Response(status_code=202) if result is None else JSONResponse(result)
