"""Authenticated local endpoint regression; no external connector."""
from fastapi.testclient import TestClient
import app as a
from test_workflows import env, login
from test_companion import setup
from test_v30 import issue, extract


def test_strict_rpc_endpoint(env):
    c=login('client@example.test',env);setup(c,env)
    raw=extract(issue(c,env))
    headers={'Authorization':'Bearer '+raw,'Content-Type':'application/json'}
    local=TestClient(a.app)
    for payload in (b'{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}',
                    b'{"jsonrpc":"2.0","id":NaN,"method":"ping"}',
                    b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}'):
        result=local.post('/mcp',content=payload,headers=headers)
        assert result.status_code==400 and result.json()['error']['code']==-32700
    result=local.post('/mcp',json={'jsonrpc':'2.0','id':True,'method':'ping'},headers=headers)
    assert result.status_code==200 and result.json()['error']['code']==-32600
    result=local.post('/mcp',json={'jsonrpc':'2.0','id':'ok','method':'ping'},headers=headers)
    assert result.status_code==200 and result.json()['id']=='ok'
