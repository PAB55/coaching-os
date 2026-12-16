"""Bounded JSON-RPC parsing for the local synthetic connector and bridge."""
import json

MAX_BYTES = 16384
MAX_RESPONSE_BYTES = 131072
MAX_DEPTH = 24
MAX_NODES = 4096
MAX_ID = 2**53 - 1


def _pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON member.')
        obj[key] = value
    return obj


def _constant(value):
    raise ValueError('Non-finite JSON number.')


def decode(raw, limit=MAX_BYTES):
    if not isinstance(raw, bytes) or len(raw) > limit:
        raise ValueError('Invalid JSON size.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs, parse_constant=_constant)
        stack = [(value, 0)]
        count = 0
        while stack:
            item, depth = stack.pop()
            count += 1
            if count > MAX_NODES or depth > MAX_DEPTH:
                raise ValueError('JSON complexity exceeded.')
            if isinstance(item, str):
                item.encode('utf-8')
            elif isinstance(item, dict):
                stack.extend((k, depth+1) for k in item)
                stack.extend((v, depth+1) for v in item.values())
            elif isinstance(item, list):
                stack.extend((v, depth+1) for v in item)
            elif isinstance(item, float):
                import math
                if not math.isfinite(item):
                    raise ValueError('Non-finite JSON number.')
        return value
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('Invalid JSON.') from exc


def valid_id(value):
    return (type(value) is int and -MAX_ID <= value <= MAX_ID) or (
        type(value) is str and len(value) <= 128 and not any(0xD800 <= ord(c) <= 0xDFFF for c in value))


def valid_response(value, request_id):
    if not valid_id(request_id) or type(value) is not dict or value.get('jsonrpc') != '2.0':
        return False
    actual = value.get('id')
    if type(actual) is not type(request_id) or actual != request_id:
        return False
    if ('result' in value) == ('error' in value):
        return False
    if 'error' in value:
        error = value['error']
        return type(error) is dict and type(error.get('code')) is int and type(error.get('message')) is str
    return type(value['result']) is dict
