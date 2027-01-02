# C12 • Resume one selected conversation exchange

Use synthetic text on a private bench. Follow [C7](C7_HANDOFF.md) to enroll
each client separately with the same compatible C6 server. Approve both
and enable only the required sender-to-recipient routes. A Founder-side
client or a home application needs its own server credential. The Founder
telemetry service stays read-only. Running a relay grants no chat access.

Install with `python -m pip install '.[handoff]'` and use the C9 enrollment
flow to obtain a client credential. On a trusted computer run
`python examples/continuity.py`. Use a private terminal without recording.
Preview text and issued codes remain in terminal scrollback. Clear it when
finished. This example neither drives the Founder UI nor invokes a model.

1. From mobile Memory select one completed pair and the approved recipient.
   Compare IDs in person. Share the code privately. Pickup consumes the
   pending item even if the expected sender differs or the response is lost.
2. Choose receive on the computer, check the sender and enter the code.
   Decline replacement first and confirm existing context is unchanged.
   Send a fresh pair and confirm RESUME. Only that pair becomes current.
3. With a separately authorized reverse route choose send and CURRENT.
   Review the server, recipient and pair. Confirm SEND, then preview on
   mobile. Check that discard leaves the chat intact. Never retry an
   uncertain send automatically.
4. For an embedded app use ConversationSession on one foreground worker.
   Call lock on lock, logout or endpoint change and drop the session.
   Render current as untrusted context only. Keep tools, commands, history,
   private notes and model invocation outside this flow. The owner can
   still disclose sensitive text in the selected pair. Review it first.

The serial relay rejects repeat ciphertext for ten minutes from acceptance,
including after pickup or retraction. It keeps up to 4096 in-memory digests
and rejects new sends while full. The SDK limits a session to 256 received
items and requires confirmation within 120 seconds of pickup. Phones remember
the last 64 confirmed ciphertext digests in process memory. Restart clears
these guards. A fresh encryption of identical text is a new transfer.
The original device keeps its copy. This is single-pair continuity only.
