"""Direct TLS transport for a private synthetic pilot; no proxy trust."""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import os
import re

NETWORKS = tuple(IPv4Network(net) for net in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10',
))
PROVIDER_PREFIXES = ('STRIPE_', 'COMPANION_', 'EMAIL_', 'RESEND_', 'ONBOARDING_')
PROVIDER_KEYS = {'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'}
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def providers_configured(environ=None):
    environ = os.environ if environ is None else environ
    return any(v and (k.startswith(PROVIDER_PREFIXES) or k in PROVIDER_KEYS)
               for k, v in environ.items())


def private_address(value):
    address = IPv4Address(value)
    if not any(address in net for net in NETWORKS):
        raise ValueError('A specific private IPv4 or authenticated overlay address is required.')
    return str(address)


@dataclass(frozen=True)
class PilotPolicy:
    bind: str
    hostname: str
    port: int
    peers: tuple

    def __post_init__(self):
        bind = private_address(self.bind)
        if bind != self.bind:
            raise ValueError('Use a canonical bind address.')
        host = self.hostname
        if len(host) > 253 or '.' not in host or not all(LABEL.fullmatch(part) for part in host.split('.')) or not any(c.isalpha() for c in host.split('.')[-1]):
            raise ValueError('Use a lowercase certificate DNS hostname.')
        if not 1024 <= self.port <= 65535:
            raise ValueError('Use an unprivileged TLS port.')
        if not 1 <= len(self.peers) <= 8 or len(set(self.peers)) != len(self.peers):
            raise ValueError('Specify one to eight unique device addresses.')
        if any(private_address(p) != p or p == bind for p in self.peers):
            raise ValueError('Device addresses must be canonical and distinct from the server.')

    @property
    def authority(self):
        return f'{self.hostname}:{self.port}'

    @property
    def origin(self):
        return 'https://' + self.authority

    def permits(self, request):
        # Uvicorn proxy_headers=False is mandatory; no forwarded-header trust.
        if request.scope.get('scheme') != 'https' or not request.client:
            return False
        if request.headers.getlist('host') != [self.authority]:
            return False
        if any(k == 'forwarded' or k.startswith('x-forwarded-') or k in ('x-real-ip', 'x-original-host', 'x-original-url')
               for k in request.headers):
            return False
        if request.url.path == '/health' and request.method == 'GET' and request.client.host == self.bind:
            return True
        if request.client.host not in self.peers:
            return False
        if request.url.path == '/mcp' or request.url.path == '/connectors' or request.url.path.startswith('/connectors/'):
            return False
        origins = request.headers.getlist('origin')
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            return origins == [self.origin]
        return not origins or origins == [self.origin]


def secure_cookies(response):
    """Apply Secure to every cookie, including deletion headers."""
    for index, (name, value) in enumerate(response.raw_headers):
        if name.lower() == b'set-cookie':
            attributes = [part.strip().lower() for part in value.split(b';')[1:]]
            if b'secure' not in attributes:
                response.raw_headers[index] = (name, value + b'; Secure')
    return response
