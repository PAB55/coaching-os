# V44 — private TLS pilot transport (not yet deployed)

This opt-in native Linux runtime is for the owner and explicitly authorized test devices on an authenticated private VPN only. Synthetic data only. No real clients, providers, external connectors, public routing, payment or production mode. Default staging remains loopback HTTP.

## Deployment prerequisites (not yet verified)

- Use a dedicated private Linux host with a device-authenticated VPN, firewall denying public ingress and permitting only explicitly authorized private device addresses to the chosen port. No NAT forwarding, public tunnel, reverse proxy or shared network. IP allowlisting is supplemental to VPN authentication, not proof of device identity.
- Provision a trusted certificate for a lowercase private DNS hostname, valid on the test phone, with DNS resolving to the exact private interface. Never disable browser certificate validation. Place the certificate chain and key in the dedicated staging directory as pilot-cert.pem and pilot-key.pem, owned by the service account, mode 0600. For a private CA, place its CA certificate in pilot-ca.pem (0600) and install trust on authorized devices through an approved mechanism. Never put keys in Git.
- Initialize a fresh dedicated synthetic staging directory with the existing init command. Do not reuse actual owner or client data. Clear all provider configuration. Keep the private network and firewall independently validated.

Example placeholders (replace addresses and hostname with the verified VPN configuration):

```sh
python staging.py pilot-serve --directory "$HOME/coaching-staging" --port 8443 --pilot-bind 100.64.0.10 --pilot-host coach.private.example --pilot-peer 100.64.0.11
python staging.py pilot-check --directory "$HOME/coaching-staging" --port 8443 --pilot-bind 100.64.0.10 --pilot-host coach.private.example --pilot-peer 100.64.0.11
```

From the authorized device, browse to https://coach.private.example:8443 using the actual configured hostname. Health uses TLS hostname/CA validation and the exact configured private address; no insecure bypass. The example is not a live URL.

## Boundaries

Direct TLS only, exact Host, exact peer addresses (1–8), no forwarded headers, exact Origin on mutations, Secure cookies including deletions, HSTS, and blocked external connector routes. TLS private bind and source checks do not replace the VPN/firewall. No automatic DNS, VPN, certificate issuance or hosting changes. Production remains locked. No actual device connectivity, full application regression or live TLS validation is claimed.

Before accepting a pilot, execute full repository and PostgreSQL checks, verify TLS and actual phone browser sign-in/logout/MFA, certificate rejection, forbidden peer, provider refusal and no public ingress; record results. Stop on failure. This does not grant commercial launch approval.

## Verification receipt

12 isolated policy tests passed locally using the exact committed policy module and test file (both Git SHA-256 blob IDs matched). Two additional full-application ASGI tests cover login, logout, cookie headers, untrusted requests, provider refusal and production lock; they are not yet executed. No actual VPN, certificate, TLS listener or phone connection was tested.

## V45 verified TLS health probe

The staging launcher delegates certificate-file validation and the direct HTTPS health probe to pilot_tls.py. The probe uses the exact configured address, hostname/CA verification, TLS 1.2 or newer, a fixed request, no redirect or DNS fallback, and a 1024-byte response limit. Private certificate/key/CA paths reject symlinks, hard links and unsafe permissions. Encrypted keys requiring interactive input are not supported by this unattended launcher.

Nine real TLS socket tests passed locally (Python 3.13.5, pytest; disposable loopback HTTPServer with ephemeral test certificates). This verifies the transport helper, not the actual Uvicorn application, phone, VPN or deployment. Full application ASGI tests, full regression, PostgreSQL, and actual device acceptance remain required. Reproduce with python -m pytest -q tests/test_v45_pilot_tls.py.
