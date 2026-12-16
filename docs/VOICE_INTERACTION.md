# 0.43.0 — voice interaction lifecycle

The existing browser voice controls now require an explicitly enabled, secure-context dictation session. Only final speech results are added to the editable draft within the existing 1200-character limit. There is no automatic send. Stop, consent withdrawal, collapsing controls, backgrounding, page exit and form submission cancel active voice operations and invalidate late callbacks. Dictation and playback are mutually exclusive. Playback uses a device-local English voice only; typed interaction remains available if unsupported.

The browser may process dictation audio remotely. This app does not collect audio, activate an external AI provider, or implement a continuous real-time voice AI connection. The existing onboarding, eligibility and crisis boundaries remain intact.

## Verification

Run `node --test tests/test_voice.js` using Node 22 or newer. Eight isolated mock-browser API tests passed locally on Node 22.16.0. Exact committed Git blob hashes verified. Actual mobile Safari microphone permissions, device voice availability, live speech, full application regression, and private HTTPS acceptance remain unverified. No release increment.

The test uses the repository's allowed `.js` source extension (CommonJS under Node). The local-sandbox CI workflow now provisions Node 22 and runs this suite before Python regression. No successful CI execution is claimed.
