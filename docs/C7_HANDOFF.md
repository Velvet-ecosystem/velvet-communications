# C7 • One exchange between two owned devices

Use synthetic content until both mobile builds, the TLS setup and the physical
devices have passed bench checks. No device history is synchronized in bulk.

## Setup

Follow C6_SERVERS.md. Pair both devices separately under the same server ID.
Approve each locally. Compare the full device IDs in Device Trust and the host
console. Stop the server and restart it with one explicitly directed route.

    PYTHONPATH=src python3 -m velvet_communications.pairing_host home "$STATE" serve "$IP" "$CHAIN" "$KEY" --handoff "$SENDER:$RECIPIENT"

Use opaque device IDs here, never tokens or handoff codes. A reverse transfer
requires its own --handoff argument. There is no wildcard or automatic grant
from status, profile, Founder or an advertised service. Restart without routes
to disable. The relay is for a private bench on a trusted host.

## Acceptance check

1. Select one completed question and answer in conversation Memory. Choose
   Encrypted handoff on Android or Send encrypted handoff on iPhone.
2. Select the matching server, enter the receiving device ID, review the
   exchange and explicitly send. Read the temporary code privately on the
   sender. Never include it in screenshots, support messages or server logs.
3. Within 120 seconds choose Receive in Memory on the other device. Choose
   the same server. Verify the sender ID before entering the private code.
   Preview the pair. Cancel to discard or approve replacing the current chat.
   No tool, speech, call or message should run. Saved memory is unchanged.
4. Verify wrong codes fail and allow a local retry while the preview flow stays
   open. A pickup consumes the encrypted item even if the response is lost.
   Closing the flow can require a fresh transfer. A queued item cannot be
   overwritten. Test expiry, revocation of either peer and receipt privacy.
5. Read-only Founder and legacy Home records have no handoff endpoint.
   This first version supports paired Android and iOS clients. It does not
   automatically forward anything to Runtime, a model, or persistent storage.

## Format and privacy

Use the C6 pinned HTTPS server prefix and fixed length text/plain POST.
The send body is device ID, token, recipient ID and standard padded Base64
box, pipe-separated. Success returns queued. Take uses the 97-byte C4
credential and returns sender ID, pipe and box. The server sees routing,
timing, credentials and size. It cannot verify what encrypted bytes contain.
The serial relay retains one pending ciphertext per receiver in process
memory. It checks the directed rule and both active registry entries on each
operation. Authorization receipts contain an event, time and caller ID only.
Expiry is enforced on access and swept during the service loop. It applies to
pickup only. Delivery cannot retract a downloaded copy or prevent a malicious
host from retaining ciphertext. Do not use an untrusted host.

Each send generates a new local 128-bit code, shown as 32 lowercase hex
characters. The code never goes to the server. AES-GCM uses the code bytes,
a fresh 12-byte nonce and a 16-byte tag. Authenticate ASCII
`velvet-c7:serverID:senderID:recipientID`. The box is nonce, ciphertext, tag.
Plaintext is UTF-8 question, one LF and UTF-8 answer. Single-line limits are
280 and 400 UTF-16 units. Reject malformed data, control characters, model
delimiters and directional overrides. Receipt and resume are separate steps.
This is a user-mediated transfer. Verify the sender and code in person.
