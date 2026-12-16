"""Private pilot certificate files and direct, verified HTTPS health probe."""
import json
import os
import socket
import ssl
import stat
from http.client import HTTPResponse


def private_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Pilot TLS file must be a private regular file.')
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('Pilot TLS file ownership or permissions refused.')


def tls_files(directory):
    paths = [directory/'pilot-cert.pem', directory/'pilot-key.pem']
    for path in paths:
        private_file(path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*map(str, paths), password=lambda: '')
    return tuple(map(str, paths))


def pilot_health(directory, pilot):
    # Use only the configured interface, never DNS routing or environment proxies.
    ca = directory/'pilot-ca.pem'
    if ca.is_symlink() or ca.exists():
        private_file(ca)
    context = ssl.create_default_context(cafile=str(ca) if ca.exists() else None)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection((pilot.bind, pilot.port), timeout=3,
                                  source_address=(pilot.bind, 0)) as raw:
        with context.wrap_socket(raw, server_hostname=pilot.hostname) as tls:
            # Fixed request and validated authority; never follow redirects or retry via DNS.
            tls.sendall(f'GET /health HTTP/1.1\r\nHost: {pilot.authority}\r\nConnection: close\r\n\r\n'.encode('ascii'))
            with HTTPResponse(tls) as response:
                response.begin()
                if response.status != 200:
                    raise ValueError('Pilot health refused.')
                data = response.read(1025)
                if len(data) > 1024:
                    raise ValueError('Pilot health response exceeds limit.')
                return json.loads(data)
