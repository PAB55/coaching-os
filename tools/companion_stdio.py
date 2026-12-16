"""Local MCP stdio bridge; never uses a remote URL or logs secrets."""
import argparse,json,os,re,stat,sys
from pathlib import Path
import httpx

def read_token(path):
    p=Path(path).expanduser()
    if p.is_symlink() or not p.is_file():raise ValueError('Private regular token file required.')
    if os.name=='posix' and stat.S_IMODE(p.stat().st_mode)&0o077:raise ValueError('Token file must have owner-only permissions.')
    with p.open('rb') as f:value=f.read(128).decode('ascii').strip()
    if not re.fullmatch(r'cos_demo_[A-Za-z0-9_-]{43}',value):raise ValueError('Invalid token.')
    return value

def forward(client,port,token,b):
    if type(b) is not dict:raise ValueError('Invalid request.')
    r=client.post(f'http://127.0.0.1:{port}/mcp',headers={'Authorization':'Bearer '+token,'Accept':'application/json, text/event-stream'},json=b)
    if r.status_code==202:return None
    if r.status_code!=200:raise ValueError('Local connector unavailable or authorization expired.')
    return r.json()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8000);p.add_argument('--token-file',required=True);args=p.parse_args()
    if not 1<=args.port<=65535:p.error('Invalid port.')
    try:token=read_token(args.token_file)
    except (OSError,ValueError,UnicodeError):raise SystemExit('Unable to read private demo token file.')
    with httpx.Client(timeout=10,follow_redirects=False,trust_env=False) as client:
        while True:
            line=sys.stdin.buffer.readline(16385)
            if not line:break
            if len(line)>16384:raise SystemExit('Oversized MCP input.')
            b=None
            try:b=json.loads(line);response=forward(client,args.port,token,b)
            except (ValueError,UnicodeError,RecursionError,httpx.HTTPError):
                if type(b) is dict and 'id' not in b:continue
                i=b.get('id') if type(b) is dict else None
                response={'jsonrpc':'2.0','id':i if type(i) in (str,int) else None,'error':{'code':-32000,'message':'Local connector unavailable. Check setup or reconnect.'}}
            if response is not None:print(json.dumps(response,ensure_ascii=True),flush=True)
if __name__=='__main__':main()
