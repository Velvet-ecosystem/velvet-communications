# Nearby Velvet

On any compatible server or Founder host, install the optional dependency with
`python -m pip install '.[discovery]'`. Add `--announce` to the existing
pairing host serve command with an explicit private IPv4 interface. Leave the flag
off for silent operation. Anyone on the multicast segment can observe the host
address, port, role and temporary code during the session.

On a second machine on the same LAN, run `python examples/discover.py 10.0.0.3`
using that machine's own private interface address. Alternatively, open Nearby
Velvet from mobile device trust and start a six-second search. Allow local network
access if prompted. Up to 32 unverified labels appear. A blocked multicast path
can leave the list empty. Manual pairing still works independently.

The DNS-SD service is `_velvet._tcp.local.` with an empty TXT record and a name
like `v1-server-012345abcdef`. Roles include server, founder and module.
The existing Founder bench uses a separate service type. A matching code helps
locate the host console but can be copied. Independently verify the IP, device ID
and certificate fingerprint through the existing pairing flow. Owner approval
is required to read protected services. Discovery grants no module commands.

## Python SDK

Use an already paired C9 client. Keep a single registry for the session.

```python
from velvet_communications.discovery import Registry

registry = Registry()
registry.refresh(client, include_profile=True)
for record in registry.records():
    print(record)
registry.forget(client)
```

Omit include_profile for status-only hosts. Refresh explicitly. Records expire
after 30 seconds and forgetting a record only clears local state. Revoke access
on the host to remove approval.

## LAN acceptance check

1. Confirm a silent host produces no new label. Restart with announcements and compare the console code on both phones.
2. Stop the host during a search and check removal after the goodbye arrives. Check that closing the view clears observations and that a finished search expires.
3. Confirm no pairing request or saved server appears from browsing. Pair manually, approve the client, refresh the profile, revoke approval and verify the next refresh removes access to the cached profile.

## C11 reconnect after a network change

On disconnect or lock call `registry.offline()` on the registry worker.
When the owner selects a saved connection, call `registry.reconnect(client)`
on that worker. This clears all observations before checking status. Only
after an approved response should the UI request a fresh server profile via
`registry.refresh(client, include_profile=True)`. Keep local tools available
while waiting. The SDK does not monitor network changes automatically.

On mobile choose Reconnect in the saved host's trust screen. A temporary
connection failure can cause one more status request after one second.
Denial, malformed replies and certificate failures require attention.
There is no fallback to another server. If the address changed, verify
the new endpoint independently. Check host receipts for uncertain writes.

Bench check with two LANs using overlapping addresses. Switch from the
approved host to a different host and verify the saved pin blocks access.
Switch back, restore connectivity and check approval again. Repeat with
approval revoked and confirm services are unavailable. Verify local notes
remain usable throughout.
