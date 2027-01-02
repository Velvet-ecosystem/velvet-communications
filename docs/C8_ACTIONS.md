# C8 • Two server actions for the private bench

Only a C6 server can opt in. Neither action applies to Founder, the legacy
Home route, general jobs, individual files or physical equipment. A profile
advertisement, pairing or C7 route by itself grants no action permission.

## Owner setup

Complete C6_SERVERS.md first. Use temporary test exchanges and confirm the
full active device IDs on the local console. The following example grants
both actions to the sender. Remove either flag to withhold that permission.
Use the existing private state directory and certificate. Device selectors
are visible in process arguments. Never put tokens or codes there.

    export PYTHONPATH=src
    python3 -m velvet_communications.pairing_host home "$STATE" serve "$IP" "$CHAIN" "$KEY" \
        --handoff "$SENDER:$RECIPIENT" \
        --allow-action "$SENDER:check" \
        --allow-action "$SENDER:retract"

Restart without the corresponding flag to withdraw a grant, or revoke a
device locally to invalidate its credential. Restarting also clears queued
exchanges and reviews. Provision each compatible server independently.

## Operate and verify

Open the saved server in Android Connection Desk or iPhone Tools. Tap Review
for the desired task. Verify the server ID and, for withdrawal, the full
recipient ID. Cancel leaves the task unexecuted. Confirm within 30 seconds.

- Check runs SQLite quick_check(1) on this pairing registry only. It returns
  a short outcome without rows, paths or diagnostic text. This is a limited
  consistency test. It does not assess the rest of the server or make repairs.
- Retract selects this sender's newest uncollected exchange. Confirming
  removes only that item. No older item or replacement is substituted if
  pickup or expiry wins the race. Delivered copies are outside this operation.
- A missing reply means the result is unknown. Inspect the local owner console
  before making a new request. Receipt times are Unix seconds.

      python3 -m velvet_communications.pairing_host home "$STATE" actions

Receipts contain the requester ID and fixed event name. No action ticket,
bearer token, exchange bytes or recipient is recorded in these action rows.
The local SQLite log is operational history. A process or disk failure after
a RAM removal can prevent recording the outcome. No automatic retry or undo.

## Adapter contract

Use the C6 server prefix, pinned TLS, fixed-length ASCII text/plain POST and
the same credential body as a status check. Only these four paths exist.

| Path suffix | Body | Success response |
| --- | --- | --- |
| review-check | credential | check, ticket and hyphen |
| review-retract | credential | retract, ticket and recipient device ID |
| run-check | credential plus ticket | check-ok or check-issue |
| run-retract | credential plus ticket | retracted |

Use a pipe between fields. The 32 lowercase hex ticket is transient. A review
supersedes the prior review by that device. Run requires a matching action,
server process, active device, explicit grant and unexpired unused ticket.
The official client requires a second tap. The server verifies possession
of credentials and ticket, not a physical gesture or biometric proof. Use
only on trusted devices. Cancel discards local confirmation. The server
review expires by itself. Reject unknown replies. Never forward arbitrary
commands, interpolate labels into paths or trigger tasks from conversation.

## Release checks

Exercise both actions and cancel on each real client. Test the wrong server,
wrong phone, revoked device, expired review, replacement exchange and dropped
response. Run the full CI matrix before integration. The bench is serial and
these operations rely on that serialization.
