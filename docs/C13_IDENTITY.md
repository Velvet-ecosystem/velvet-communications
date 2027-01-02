# C13 • One Velvet across approved enrollments

The local owner assigns an opaque 32-character lowercase hexadecimal Velvet ID.
Use the same ID on independently verified servers only if you want those
servers to be able to correlate that identity. A matching label cannot prove
who owns a different server. Verify each server ID and certificate separately.
The ID is never an invitation, access token or permission to execute an action.

## Enable on a bench

1. Follow C6 and C7 to enroll and approve each personal client independently.
   Finish pending pickups first. Keep shared or guest devices unbound.
2. At the private owner console run
   `python -m velvet_communications.pairing_host home "$STATE" bind-identity`.
   Compare the full device ID with the phone. Choose NEW for the first binding.
   Record the Velvet ID privately and type BIND. Repeat using that Velvet ID
   for other personal clients. The home role works on any compatible server.
3. In device trust choose the saved server and Check Velvet identity. Compare
   all digits. A paired Founder-side SDK client can call
   `client.velvet_identity()` against that server. Founder telemetry is unchanged.
4. Test one explicitly authorized C7 route with synthetic content. Check that
   an unassigned client and a second identity cannot receive even with a route.
   The recipient must still preview and confirm the single exchange.

## Operational boundaries

Before the first binding existing C7 routes keep working. The first binding
permanently enables same-identity checks for every conversation route in
that registry. This also blocks pickup of earlier queued items. Let them
expire or retract them. Revoking the last binding keeps the policy enabled.
To change membership revoke the device, enroll again and review its routes.
Use C13 or newer on every process serving this registry. Older binaries do
not enforce these checks.

Only a currently approved device can retrieve its own assigned ID over the
pinned server endpoint. Each send and pickup checks active credentials, the
directed route and membership. No conversation history, profile, action grant
or local saved memory is synchronized. Revocation cannot recall a downloaded
copy. Guest separation is per enrollment. An unlocked personal app still
represents its owner. Lock it before sharing a device. No in-app user switching
or per-message sensitivity classifier is provided.
