# C6 • Multiple compatible servers

A server is a logical installation. The 32 lowercase hex ID is generated once
in its private registry. It identifies a record independently of vendor, OS,
processor, IP, fingerprint and advertised services. It is a selector visible
in URLs, never a password, Riven identity or proof of possession. Verify both
the ID and certificate fingerprint directly at the intended server.

## Compatibility

Implement the HTTPS contract below on a compatible server or an adapter on
its private network. The reference bench uses Linux, Python 3.8+ and SQLite.
It can run in a VM or container with its own persistent, owner-only volume.
The phones currently accept explicit RFC1918 IPv4 endpoints with port, system
TLS trust, IP SAN and pinned leaf certificate. Remote use requires suitable
private routing. Do not expose the bench on the internet. A stock NAS, SMB
share or unrelated web service cannot answer this API by itself.

## Two-server commissioning

1. Follow the certificate and local owner steps in C4_PAIRING_BENCH.md. Use
   separate private state directories and separate TLS keys for A and B.
   Never clone a live registry. On each host run the home role. It is the C4
   non-vehicle enrollment namespace, independent of what the server offers.
   For example, with the environment set to local paths and private IP:

       export PYTHONPATH=src
       python3 -m velvet_communications.pairing_host home "$STATE" serve "$IP" "$CHAIN" "$KEY"

2. On each console obtain an invitation with the same role and directory.
   Enter the server ID under Manage HOME pairing on Android or Home device
   trust on iPhone. Choose Add compatible server, then enter the endpoint,
   certificate fingerprint and one-time invitation. Compare the full pending
   device ID and approve locally. Existing C4 Home entries remain separate.

       python3 -m velvet_communications.pairing_host home "$STATE" invite
       python3 -m velvet_communications.pairing_host home "$STATE" approve

3. Check approval. Profile access is disabled by default. Stop the bench and
   restart with the approved device ID in READER and explicit declarations.
   The ID is visible to local process inspection. Do not pass a bearer token.
   Repeat --profile-reader for each permitted phone.

       python3 -m velvet_communications.pairing_host home "$STATE" serve "$IP" "$CHAIN" "$KEY" --profile-reader "$READER" --offer storage --offer backup

4. Use Check server profile. Verify A and B independently. A successful
   check demonstrates reachability at that instant and describes the owner's
   declarations. It cannot establish service health or authorize operations.
   There is no automatic discovery, polling, synchronization or control.
5. Revoke A locally and verify A refuses reads while B still responds.
   Forgetting A on the phone only removes A's local record. Restart B with
   the same state to confirm ID persistence. For a new address or certificate,
   revoke and forget first, then independently verify and enroll again.
   For replacement hardware use fresh state and fresh enrollment until a
   verified migration procedure exists. Do not restore old approval state.

## Minimal adapter contract

POST /v1/pair/server/{id}/{action} with text/plain, exact ASCII bytes,
Content-Length, no redirects or caching. Reject mismatched IDs before consuming
an invitation. Redact request paths and bodies from logs. Apply C4 expiry,
owner approval and revocation rules. All successful responses are HTTP 200.

| Action | Body | Response |
| --- | --- | --- |
| redeem | 64 lowercase hex one-use invitation | 32 lowercase hex device ID, pipe, 64 lowercase hex token |
| status | device ID, pipe, token | approved or denied |
| profile | device ID, pipe, token | server-v1, pipe, server ID, pipe, service list |

The service list is a canonical comma-separated subset in this order
`storage,inference,automation,media,jobs,backup` or a single hyphen for none.
Do not add whitespace, duplicates, free text, room names or occupant details.
Reject unknown values. Devices must match the profile ID to the selected record.
An approved device also needs explicit profile-reader permission. Refuse
failures with empty non-200 responses. Service names never become action URLs.
