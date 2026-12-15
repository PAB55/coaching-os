"""Shared request boundaries for the local synthetic application."""
import hmac
import re
from fastapi import HTTPException, Request
from starlette.requests import ClientDisconnect


def token_equal(expected: str, supplied: str) -> bool:
    # compare_digest(str, str) raises TypeError on non-ASCII user input.
    if not isinstance(expected, str) or not isinstance(supplied, str):
        return False
    if not expected.isascii() or not supplied.isascii() or len(supplied) > 512:
        return False
    return hmac.compare_digest(expected, supplied)


async def bounded_body(req: Request, limit: int) -> bytes:
    lengths = req.headers.getlist('content-length')
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,12}', lengths[0]):
            raise HTTPException(400, 'Invalid content length.')
        if int(lengths[0]) > limit:
            raise HTTPException(413, 'Request too large.')
    data = bytearray()
    try:
        async for chunk in req.stream():
            if len(chunk) > limit - len(data):
                raise HTTPException(413, 'Request too large.')
            data.extend(chunk)
    except ClientDisconnect:
        raise HTTPException(400, 'Incomplete request.') from None
    if lengths and len(data) != int(lengths[0]):
        raise HTTPException(400, 'Incomplete request.')
    return bytes(data)
