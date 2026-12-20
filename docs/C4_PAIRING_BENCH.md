# Founder and Home enrollment bench

Run on a private, isolated Linux bench with Python 3.8+ and a dedicated OS owner.
The console trusts that local account. There is no separate owner login here.
Keep untrusted users off that account. Never forward the port or expose this
bench to the internet. The single-thread listener limits connections to 30 per
minute globally. A slow or noisy client can block other clients.

By default the sole remote result after enrollment is whether the registry currently
allows status.read. No telemetry, Runtime authorization, memory or physical control
is exposed in this default mode. This does not replace the temporary iOS uptime bench.

## Provision locally

Use a different certificate and private state per host. Both phone clients
require platform trust, the actual private IPv4 address as a certificate IP SAN,
and the SHA-256 fingerprint of the leaf DER certificate. A bare self-signed
test leaf will fail on a stock phone. Confirm mobile trust provisioning before
trying an actual pairing. Keep private keys, SQLite state and invitations out
of source control, chat, captures and backups. Use a leaf-first PEM chain and
an owner-only private key. Use synchronized local clocks.

From the repository root set PYTHONPATH=src in both owner terminals. Replace
the example address and file paths with those of the bench.

    export PYTHONPATH=src
    python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 serve 10.0.0.2 /private/chain.pem /private/host.key

In the second terminal, with the same account and directory, run

    export PYTHONPATH=src
    python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 invite

Enter the printed endpoint, independently checked fingerprint and one-time
invitation on the phone. Keep the terminal private and clear scrollback.
The invite lasts 120 seconds. Once redeemed, compare the complete ID on both
screens and approve within another 120 seconds.

    python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 list
    python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 approve

Check approval on the phone. Repeat using home on the other host. To test
revocation, record the opaque ID locally before forgetting on the phone.

    python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 revoke

Check the same phone again. Expect denied on Founder and an unchanged Home
result. Stop the service with Ctrl-C. Loss of connectivity means unknown,
never a cached approval. Review DEVICE_TRUST.md for storage and recovery limits.

## Wire checks

POST /v1/pair/{founder|home}/redeem with exactly 64 lowercase hex characters.
A successful response contains 32 lowercase hex digits, a pipe and 64 lowercase
hex digits. POST that 97-byte body to /v1/pair/{founder|home}/status for
approved or denied. Both requests use text/plain, fixed Content-Length and no
extra whitespace. No redirects, cookies or remote administrative operations.

    PYTHONPATH=src python3 -m unittest discover -s tests -p test_pairing_host.py

Tests require OpenSSL with -addext and use ephemeral loopback credentials only.

## Optional C5 Founder reading

By default this is still an enrollment bench. No phone can read host metrics
unless the operator opts in separately. See [Founder readings](C5_FOUNDER.md).

For multiple compatible non-vehicle servers see [C6](C6_SERVERS.md).
