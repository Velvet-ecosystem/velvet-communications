# C17 • Ecosystem status

Open Home device trust → Ecosystem status. Opening the screen does not contact
a host. Check status uses the existing pinned status route for one saved
Founder, legacy Home or compatible server enrollment. An unchecked or
unverified row does not establish that the host is offline.

## Enable optional presence

On any compatible server, enroll and approve each participating client and
complete [C13 identity binding](C13_IDENTITY.md). Add a separate argument
for each permitted enrollment to the existing home serve command.

    --surface "${PHONE_ID}:android" --surface "${CAR_ID}:founder"

Roles are owner-assigned labels. Choose android, iphone, founder, home,
module or server. The limit is 16 distinct enrollments per server. Use a
separately enrolled server client on Founder. Its read-only vehicle endpoint
does not publish presence. No background heartbeat runs.

On the phone choose Check in · share role. On a paired SDK client use
`snapshot = client.check_in()`. This publishes the configured role for
30 seconds to other participating, active enrollments of the same identity
on this server. A lost response can still mean the check-in was recorded.
Closing the view clears its display. The server entry expires independently.

The response is a point-in-time list of other roles seen in the preceding
30 seconds. Repeated roles represent distinct clients. Devices may already
have disconnected. The mobile display expires after 30 seconds. Recheck for
a fresh observation. SDK callers should also clear on disconnect, lock or
expiry. Never use this snapshot as permission to start a service or as a
vehicle readiness signal.

The server returns advertised capabilities only for an existing C6 profile
reader. In the SDK, offers=None means private and an empty tuple means no
services advertised. Advertisements give no execution rights. Nearby DNS-SD
hints remain separate. Check-in responses omit device IDs, addresses, tokens
and Velvet IDs. The host retains its ordinary local authorization receipt.

## Bench

1. Check status from A and check in from B. B should see no role for A.
2. Check in from A within 30 seconds. Confirm B's role is listed. Repeat
   from a different identity and verify isolation.
3. Revoke B or wait 30 seconds and check in again from A. B should be absent.
4. Compare a profile reader and a non-reader. Test a changed certificate,
   interrupted connection and a legacy host. No previous services should
   remain on the refreshed row. Verify lock and background clearing on phones.
