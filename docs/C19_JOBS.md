# C19 • Tracked server integrity check

This first job runs SQLite integrity_check(1) on the pairing database.
It accepts no SQL, file names, model inputs or commands. Only a summary
leaves the server. The check reads the database and the job ledger and
local receipts record its progress. Use one server process per registry.

## Enable and use

On any compatible C6 server, approve the enrollment and add
`--allow-action "${DEVICE_ID}:audit"` to the serve command. The jobs
advertisement, profile access, and C8 check grant do not confer this
permission. Optionally advertise jobs for discovery in C18. Founder’s
read-only telemetry endpoint cannot take jobs.

In the selected server trust screen choose Review · Queue server integrity
check. Compare the server and job IDs and confirm within 30 seconds.
Check latest integrity job reads the last accepted job for this enrollment.
After a lost reply return to the same server and compare the full job ID.
An absent or different ID does not confirm the submitted job. Never
automatically resubmit or switch hosts. A new review creates a different
ticket and a new confirmation authorizes a separate execution.

## SDK

Call client.submit_audit(confirm) with a callback that shows the server ID
and job ID, retains the expected ID privately before submission and returns
True only on explicit approval. Cancellation returns None. Call
client.latest_audit(expected_id) after reconnecting. A mismatched ID raises
ProtocolError. With no argument latest_audit returns the latest job or None.

## Delivery semantics

The pinned server routes review-audit and latest-audit take the C4 credential.
run-audit additionally takes the 32-hex review ticket. The accepted reply
and subsequent status use audit|ticket|state. The serial bench commits queued
before responding. Its service loop records running before the fixed check.
A two-second SQLite progress deadline limits work. The server can be busy
during execution, so polling usually observes queued or a terminal result.
States ok and issue report the integrity outcome. Failed means an error or
timeout. Interrupted means the worker was lost and the outcome is uncertain.

Only the latest job is retained per enrollment. Replays of its ticket return
its status. Superseded tickets lack a live review and are refused. A restart
preserves terminal results and does not replay unfinished jobs. Revocation
deletes the enrollment's job and prevents future status reads. A job already
executing can finish before revocation commits. Check local receipts with
the actions console command. Receipts omit tickets and database rows.

## Bench checks

Use a synthetic registry. Cancel a review, expire a ticket, interrupt the
connection after confirmation and query the same ID. Verify a single
action-audit-running receipt. Repeat after restart and with an unapproved
second device. Test physical app backgrounding and recovery before release.
