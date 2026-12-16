"""Real TLS tests on disposable loopback sockets, not a private VPN deployment."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import ssl
from threading import Thread
from types import SimpleNamespace

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import pytest

from pilot_tls import pilot_health, tls_files

HOST = 'coach.private.example'
HEALTH = b'{"status":"ok","mode":"sandbox","live":false}'


@pytest.fixture
def certificates(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, hashes.SHA256()))
    for filename, content in (
        ('pilot-cert.pem', cert.public_bytes(serialization.Encoding.PEM)),
        ('pilot-ca.pem', cert.public_bytes(serialization.Encoding.PEM)),
        ('pilot-key.pem', key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())),
    ):
        path = tmp_path/filename
        path.write_bytes(content)
        path.chmod(0o600)
    return tmp_path


@contextmanager
def listener(directory, *, status=200, body=HEALTH):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == '/health'
            assert self.headers['Host'] == f'{HOST}:{self.server.server_port}'
            self.send_response(status)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*tls_files(directory))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        # The health client is tested directly on loopback. The real PilotPolicy
        # still rejects loopback as a pilot bind address.
        policy = SimpleNamespace(bind='127.0.0.1', hostname=HOST,
                                 port=server.server_port, authority=f'{HOST}:{server.server_port}')
        try:
            yield policy
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_verified_tls_health(certificates):
    with listener(certificates) as policy:
        assert pilot_health(certificates, policy) == {'status':'ok','mode':'sandbox','live':False}


def test_wrong_hostname(certificates):
    with listener(certificates) as policy:
        policy.hostname = 'wrong.private.example'
        with pytest.raises(ssl.SSLCertVerificationError):
            pilot_health(certificates, policy)


def test_untrusted_certificate(certificates):
    with listener(certificates) as policy:
        (certificates/'pilot-ca.pem').unlink()
        with pytest.raises(ssl.SSLCertVerificationError):
            pilot_health(certificates, policy)


@pytest.mark.parametrize('status,body', [(302, HEALTH), (503, HEALTH), (200, b'x'*1025), (200, b'not-json')])
def test_bad_health_response(certificates, status, body):
    with listener(certificates, status=status, body=body) as policy:
        with pytest.raises(ValueError):
            pilot_health(certificates, policy)


def test_private_tls_file_permissions(certificates):
    (certificates/'pilot-key.pem').chmod(0o644)
    with pytest.raises(ValueError):
        tls_files(certificates)


def test_symlink_ca_refused(certificates):
    with listener(certificates) as policy:
        ca = certificates/'pilot-ca.pem'
        ca.unlink()
        ca.symlink_to(certificates/'pilot-cert.pem')
        with pytest.raises(ValueError):
            pilot_health(certificates, policy)
