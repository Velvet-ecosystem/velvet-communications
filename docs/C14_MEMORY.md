# C14 • Selective memory cards

Use synthetic data for the first bench run. Each enrollment has one preference,
one fact and one project card. Manually enter a single line of up to 400 UTF-16
units. Cards never import notes, contacts, conversations or system settings.
The owner must screen the text. A category cannot detect sensitive information
typed into it. Cards are reference data only. No model or command runs on import.

## Configure any compatible server

Enroll two clients, approve them and bind both to the same Velvet ID per
[C13](C13_IDENTITY.md). Add the following to the existing server serve command.

    --memory-route "$SENDER:$RECIPIENT"

Use the enrollment IDs. Add the reverse route separately if needed. A conversation
handoff route grants no memory transport. Founder can participate as a paired
server client using the Python SDK with the handoff extra installed.

## Mobile bench

1. Open Memory → Shared memory cards and choose a server. Save a synthetic
   project card on both phones with different values. Check that local editing
   works without the LAN.
2. Select the saved card, compare recipient IDs and explicitly send. Give the
   one-time code to the intended recipient privately. A timeout leaves delivery
   uncertain. Check the other device before retrying.
3. Within two minutes receive once, compare the sender and enter the code.
   Choose Keep local. Confirm no change. Send again and choose Use incoming.
   Confirm that preference and fact stay unchanged. Reopen after an app restart.
4. Try another identity and a revoked device. Both must be refused. Remove
   the local server enrollment and confirm its cards are unavailable.

## SDK

Use one MemorySync instance per unlocked enrollment on one worker. Its cards are
session-only. The caller supplies UI review callbacks and a separate private
store if persistence is needed.

```python
from velvet_communications.memory_sync import Card, MemorySync

outbox = MemorySync(sender_client)
card = Card("project", "Bench wiring diagram revision 2")
outbox.save(card, expected=None)
code = outbox.share(recipient_id, card, confirm=review_destination_and_text)
# On the receiving device after a confirmed send and private code exchange
inbox = MemorySync(recipient_client)
inbox.receive(sender_id)
review = inbox.preview(private_code)
inbox.apply(review, replace=owner_accepts(review.local, review.incoming))
```

A stale local value rejects replacement. No automatic merge, background sync,
remote deletion or clock-based winner exists. Deletion is local. Lock the SDK
with lock() and discard the instance when changing users.

## Boundaries

Mobile cards use Android Keystore-backed encryption or device-only iOS Keychain
storage. Devices can retain local copies after server revocation. The relay
checks identity and route at both send and pickup. Its separate memory-send
and memory-take operations use C7 framing with authenticated context
`velvet-c14:serverID:senderID:recipientID`. The encrypted payload is category,
LF and value. The relay sees endpoints, size and timing. Pickup consumes the
box even if the receiving device discards it or loses the reply. Pending cards
expire after 120 seconds. C8 conversation retraction does not retract cards.
