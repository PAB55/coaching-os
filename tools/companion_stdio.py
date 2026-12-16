"""Local MCP stdio bridge; never uses a remote URL or logs secrets."""
import argparse,json,os,re,stat,sys
from pathlib import Path
import httpx

# Running this file directly places tools/, not the repository root, on sys.path.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from connector_protocol import decode, valid_id, valid_response, MAX_BYTES, MAX_RESPONSE_BYTES


def read_token(path):
    p=Path(path).expanduser()
    if p.is_symlink() or not p.is_file():raise ValueError('Private regular token file required.')
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    with os.fdopen(os.open(p,flags),'rb') as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>128:
            raise ValueError('Private regular token file required.')
        if os.name=='posix' and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077):
            raise ValueError('Token file must be owned by this account with owner-only permissions.')
        data=f.read(129)
    if len(data)>128:raise ValueError('Invalid token file length.')
    value=data.decode('ascii').strip()
    if not re.fullmatch(r'cos_demo_[A-Za-z0-9_-]{43}',value):raise ValueError('Invalid token.')
    return value


def forward(client,port,token,b):
    if type(b) is not dict or ('id' in b and not valid_id(b['id'])):raise ValueError('Invalid request.')
    with client.stream('POST',f'http://127.0.0.1:{port}/mcp',headers={'Authorization':'Bearer '+token,'Accept':'application/json, text/event-stream'},json=b) as r:
        if r.status_code==202 and 'id' not in b:return None
        if r.status_code!=200 or 'id' not in b:raise ValueError('Local connector unavailable or authorization expired.')
        data=bytearray()
        for chunk in r.iter_bytes():
            if len(chunk)>MAX_RESPONSE_BYTES-len(data):raise ValueError('Oversized MCP response.')
            data.extend(chunk)
        response=decode(bytes(data), MAX_RESPONSE_BYTES)
        if not valid_response(response,b['id']):raise ValueError('Invalid MCP response.')
        return response


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8000);p.add_argument('--token-file',required=True);args=p.parse_args()
    if not 1<=args.port<=65535:p.error('Invalid port.')
    try:token=read_token(args.token_file)
    except (OSError,ValueError,UnicodeError):raise SystemExit('Unable to read private demo token file.')
    with httpx.Client(timeout=10,follow_redirects=False,trust_env=False) as client:
        while True:
            line=sys.stdin.buffer.readline(MAX_BYTES+1)
            if not line:break
            if len(line)>MAX_BYTES:raise SystemExit('Oversized MCP input.')
            b=None
            try:b=decode(line);response=forward(client,args.port,token,b)
            except (ValueError,UnicodeError,RecursionError,httpx.HTTPError):
                if type(b) is dict and 'id' not in b:continue
                i=b.get('id') if type(b) is dict else None
                response={'jsonrpc':'2.0','id':i if valid_id(i) else None,'error':{'code':-32000,'message':'Local connector unavailable. Check setup or reconnect.'}}
            if response is not None:print(json.dumps(response,ensure_ascii=True),flush=True)
if __name__=='__main__':main()
