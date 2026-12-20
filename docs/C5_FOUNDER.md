# C5 • Read Founder status

Keep the bench isolated. Complete [C4 pairing](C4_PAIRING_BENCH.md) first.
Only the Founder role can enable this read. Home and demo records are separate.

1. On the Founder host, use the existing provisioned Runtime environment and
   owner account. Check that the local Runtime command
   `python3 velvet_cli.py telemetry --detail summary` succeeds. Court must
   permit observe.telemetry for host. Stop here on denial. Do not bypass
   continuity, provisioning, receipts or Court for phone testing.
2. Stop the pairing bench. Start it again from the trusted Runtime checkout
   with the Communications src directory on PYTHONPATH. Use the same private
   state directory, TLS chain, key and endpoint. Set READER locally to the
   complete approved device ID from the owner console. It is a pseudonymous
   selector, visible in process arguments. Never supply an invitation or token.

       PYTHONPATH=/path/to/velvet-communications/src python3 -m velvet_communications.pairing_host founder ~/.velvet-c4 serve 10.0.0.2 /private/chain.pem /private/host.key --reader "$READER"

3. In Android Connection Desk → Manage FOUNDER pairing or iPhone Tools →
   Founder device trust, tap Read Founder status. Compare the time since host
   boot, available RAM and free root disk against a local summary. The phone
   shows the local receipt time. Values are a single reading, never a claim of
   vehicle readiness. No background listener runs on the phone.
4. Check an approved second phone omitted from the reader list. Its approval
   check may succeed but the reading must fail. Repeat --reader explicitly
   for each intended device. Restart without any --reader to disable C5.
   Revoke on Founder and verify that the next request shows no previous values.
5. Test Runtime loss and policy denial with a bench fixture. Never weaken a
   live policy. The phone should show unavailable. Stop with Ctrl-C.

The bench makes a fresh local, receipted Runtime request as its configured
host identity. Court does not authenticate the phone itself. C4 verifies the
device before and after the observation, so a successful reading produces
two local status permission checks. An in-flight revocation caught at the
second check suppresses the response. The host does not forward process
identifiers, locations, ledger contents, memory data, private errors or CAN.

POST /v1/pair/founder/snapshot uses the same 97-byte HTTPS credential body
as C4 status. A successful response is exactly founder-v1|12345|66|45 for
12,345 seconds of uptime, 66 percent available RAM and 45 percent free root
disk. Values are unsigned canonical decimal integers. Percentages round down.
Reject readings older than five seconds at the host. Disabled or malformed
requests return 400, refused devices 403 and unavailable observations 503.
The optional Runtime import is services.local_status_client.request_host_telemetry.
No direct host data fallback is used. This serial bench remains unsuitable
for production or unattended deployment.
