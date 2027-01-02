# C18 • Local-first service planning

In Ecosystem status select inference, storage, automation, media, jobs or
backup. Select Compare profile on each server you want to consider. This
contacts only that saved endpoint over pinned HTTPS. It does not check in,
publish presence, transmit a task or query nearby announcements. Existing
profile-reader permissions apply. Each server's result expires in 30 seconds
and is cleared immediately on a new probe of that server.

Local inference gets first preference. Android checks ABI and model file
size provisionally. The normal inference path still verifies the hash and
free RAM. iOS checks on-device model availability. Other categories compare
server listings only. When multiple servers advertise a match the preview
lists them for owner review. A listed server may lack execution permission
or be unable to complete the request. No data or job is automatically sent.

## SDK

Use a session-scoped Registry on one worker. Obtain the allowed candidates
from the owner's choices and the application's data policy. Leave candidates
empty for a private or local-only request. Unknown services fail closed.

```python
from velvet_communications.discovery import Registry

registry = Registry()
if not local_ready and remote_allowed:
    for client in selected_servers:
        registry.refresh(client, include_profile=True)
plan = registry.plan("inference", local_available=local_ready,
                     candidates=selected_servers if remote_allowed else ())
```

Planning performs no I/O. The possible states are local, unavailable,
review and choose. For review or choose, present the candidate endpoint
and enrollment pairs privately. After selection use
`registry.review(plan, selected_client)` to recheck only that client.
Expired observations require a new explicit profile refresh. On disconnect
or lock call registry.offline() and discard outstanding plans.

Review never dispatches work. The application must independently enforce
identity, per-service authorization, data boundaries and confirmation at
execution time. Never retry a write through another service automatically.

## Bench

Compare two servers offering media. Check that both appear. Revoke one
and compare again. Verify the old result disappears even on network failure.
Wait 30 seconds and check expiry. With networking disconnected confirm that
local AI remains selectable on a prepared phone. Verify that a profile
comparison never adds a role to the check-in list.
