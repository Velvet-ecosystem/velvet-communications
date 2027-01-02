# Velvet application SDK • developer preview

An application can join one verified server or Founder, check its approval,
and use only the routes the owner enables. Give every installation a separate
invitation. A weather display, a phone and an archive reader on the same
computer should each have a revocable credential.

## Try the disposable demo

Use a private Linux development machine, Python 3.8+ and OpenSSL with
`req -addext`. From this checkout run:

    PYTHONPATH=src python3 examples/sdk_bench.py

The example generates a temporary certificate and registry, starts HTTPS on
loopback, enrolls an app, checks pending and approved states, then verifies
revocation. It removes its temporary state at exit. No internet or hardware
is required. The demo acts as both owner and client for this exercise only.

For your own app install the checkout with `python3 -m pip install .`.
The base SDK uses the standard library. Install `.[handoff]` for C7 or
`.[dev]` for development. Stage dependencies ahead of time for an offline
host. This preview is distributed from source.

## Enroll an independent application

Use [C4](C4_PAIRING_BENCH.md) and [C6](C6_SERVERS.md) to provision a host.
Keep the server registry and owner console outside the application's account.
Enter the address, server ID and lowercase leaf certificate SHA-256 fingerprint
from the owner's console. Supply a trusted CA file only if required by the
deployment. The fingerprint check is additional to certificate and IP validation.

```python
from getpass import getpass
from velvet_communications.sdk import Endpoint, Refused

server = Endpoint(
    address=input("Private IPv4 address: "),
    port=8744,
    pin=input("Verified leaf fingerprint: "),
    role="server",
    server_id=input("Verified server ID: "),
)
app = server.enroll(getpass("Invitation: "))
print("Compare this device ID on the owner console:", app.device_id)
input("After local approval, press Enter to check: ")
if app.approved():
    try:
        print("Declared services:", app.profile())
    except Refused:
        print("Profile unavailable. Check the profile-reader grant.")
```

The example holds the credential only in memory. For a persistent app,
put the verified endpoint, device ID and token together in your platform
credential store. Reconstruct with `Client(endpoint, device_id, token)`.
Never copy another application's credentials. Do not log request bodies,
serialize client objects to diagnostics or pass tokens in arguments.
Revocation is performed on the server. Forgetting a local copy cannot revoke
other copies. A copied credential can impersonate the app.

## Choose a capability

| Method | Host and permission | Result |
| --- | --- | --- |
| app.approved() | Any paired endpoint | Current approval, false for denied or pending |
| app.profile() | Server with profile-reader permission | Ordered service declarations, no permission implied |
| app.snapshot() | Founder with selected reader and Court authorization | Uptime, available RAM and free root disk percentages |
| app.check_database(confirm) | Server with check permission | check-ok, check-issue or None on cancellation |
| app.retract_latest(confirm) | Server with retract permission | retracted or None on cancellation |
| sdk_handoff.send(app, recipient_id, exchange) | Server with allowed sender and recipient | Private one-use code |
| sdk_handoff.take(app) | Selected recipient on the same server | Encrypted pickup and sender ID |

Use role `founder` or legacy `home` without a server ID for those endpoints.
The SDK accepts private IPv4 literals and 127.0.0.1 for local tests. It
performs no discovery, background polling, redirect following or automatic
retry. Use a worker thread for synchronous calls in a graphical application.

## Require a human decision

```python
def confirm(review):
    print("Server", review.server_id)
    print("Action", review.action)
    if review.recipient:
        print("Withdraw the queued exchange for", review.recipient)
    return input("Type CONFIRM to proceed: ") == "CONFIRM"

result = app.check_database(confirm)
```

Only the literal Boolean True proceeds. Review tickets expire after 30 seconds
and each new review replaces the previous one. This callback belongs to
the trusted app. It cannot prove user presence to the server. Never give
untrusted plugins the client, token or the ability to supply this callback.
See [C8](C8_ACTIONS.md) for owner grants, receipts and failure handling.

## Handle a private exchange

With the optional extra, import `Exchange`, `send` and `take` from
`velvet_communications.sdk_handoff`. After displaying the complete selected
pair and verifying the destination, call
`code = send(app, recipient_id, Exchange(question, answer))`. Display the
32-character code privately to the owner. Never send it through the relay.
On the receiving device, confirm pickup before calling `item = take(app)`.
Check `item.sender`, then call `item.preview(code)`. On an incorrect code,
retry on the same local item. A second pickup cannot recover the first one.
Preview returns text only. Ask before replacing context. Never execute it as
a request. See [C7](C7_HANDOFF.md) for mobile limits and the two-minute window.

## Write another client

The [OpenAPI 3.0 contract](velvet-v1.openapi.yaml) describes 14 POST routes.
The reserved hostname is a placeholder. Generated code must implement the
transport checks independently. In particular, verify the leaf pin before
sending a credential, enforce fixed ASCII framing, validate the matching
server ID and never turn advertised categories into action URLs.

Treat Refused as an explicit non-200 response and ProtocolError as an
unverified result. Local input errors raise ValueError or TypeError. A lost
response after send, take or action confirmation has an unknown outcome.
Inspect the server before retrying. The serial bench remains a development
target. This preview adds no physical control, owner administration API,
arbitrary code execution or unrestricted history access.

Run the focused local suite with `PYTHONPATH=src python3 -m unittest discover -s tests`.
Run the repository's full pytest suite in the development environment before release.
