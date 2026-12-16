import os
import httpx
import pytest
from connector_protocol import decode, valid_id, valid_response, MAX_BYTES, MAX_RESPONSE_BYTES
from tools.companion_stdio import read_token, forward

TOKEN='cos_demo_'+'a'*43


@pytest.mark.parametrize('raw', [b'{"id":1,"id":2}',b'{"p":{"x":1,"x":2}}',b'{"x":NaN}',b'{"x":1e999}',b'{"x":"\\ud800"}',b'\xff',b'['*26+b'0'+b']'*26,b' '* (MAX_BYTES+1)])
def test_invalid_json(raw):
    with pytest.raises(ValueError):decode(raw)


def test_valid_json():
    assert decode(b'{"id":1,"params":{"minutes":5}}')['params']=={'minutes':5}


@pytest.mark.parametrize('value', [None,True,1.0,2**53,'x'*129,'\ud800'])
def test_invalid_id(value):
    assert not valid_id(value)


def test_response_correlation():
    assert valid_response({'jsonrpc':'2.0','id':1,'result':{}},1)
    assert not valid_response({'jsonrpc':'2.0','id':True,'result':{}},1)
    assert not valid_response({'jsonrpc':'2.0','id':2,'result':{}},1)
    assert not valid_response({'jsonrpc':'2.0','id':1,'result':{},'error':{}},1)
    assert valid_response({'jsonrpc':'2.0','id':1,'error':{'code':-32600,'message':'Invalid request.'}},1)


def test_token_file(tmp_path):
    p=tmp_path/'token';p.write_text(TOKEN);p.chmod(0o600)
    assert read_token(p)==TOKEN
    if os.name=='posix':
        link=tmp_path/'alias';os.link(p,link)
        with pytest.raises(ValueError):read_token(p)
        link.unlink();p.chmod(0o644)
        with pytest.raises(ValueError):read_token(p)
        p.chmod(0o600)
    p.write_text(TOKEN+' '*130)
    with pytest.raises(ValueError):read_token(p)


def test_bridge_success_and_notification():
    def handler(req):
        assert req.url.host=='127.0.0.1' and req.headers['authorization']=='Bearer '+TOKEN
        message=decode(req.content)
        if 'id' not in message:return httpx.Response(202)
        return httpx.Response(200,json={'jsonrpc':'2.0','id':message['id'],'result':{}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as h:
        assert forward(h,8000,TOKEN,{'id':1})['id']==1
        assert forward(h,8000,TOKEN,{'method':'notifications/initialized'}) is None


@pytest.mark.parametrize('status,body', [(202,b''),(200,b'{"jsonrpc":"2.0","id":2,"result":{}}'),(200,b'x'*(MAX_RESPONSE_BYTES+1)),(200,b'{"jsonrpc":"2.0","id":1,"id":1,"result":{}}'),(403,b'{}')])
def test_bridge_rejects_bad_reply(status,body):
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(status,content=body))) as h:
        with pytest.raises(ValueError):forward(h,8000,TOKEN,{'id':1})


def test_large_valid_reply():
    answer={'jsonrpc':'2.0','id':1,'result':{'content':'x'*(MAX_BYTES+1)}}
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=answer))) as h:
        assert forward(h,8000,TOKEN,{'id':1})==answer
