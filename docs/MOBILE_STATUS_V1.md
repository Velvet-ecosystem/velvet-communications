# Mobile status v1 • C1 and C2

Run from the checkout with Python 3.8 or newer.

    PYTHONPATH=src python -m velvet_communications.mobile_demo
    PYTHONPATH=src python -m unittest discover -s tests -p test_mobile_demo.py

Both phone clients can consume [the same 12 vectors](../examples/mobile-status-v1.json).
The query and reply strings hold exact UTF-8 payloads. A null reply represents silence.
Use only in an explicitly selected simulation screen. Keep Demo visible even when ready.
These records must never enter a live adapter, device registry or continuity history.

## Exchange

Use one in-memory V2VEnvelope per message. The client is demo-android or demo-ios.
The device is demo-founder (vehicle) or demo-home (house). Each poll has a unique
increasing integer millisecond tick per route on one simulated clock.
Message ID is source:destination:tick using the sender's tick. TTL is 5000 ms,
hop limit 1, normal priority and no acknowledgement. Reverse the route for replies.

- velvet.demo.status.query.v1 carries only simulation=true.
- velvet.demo.status.reply.v1 carries simulation=true, request_id matching the
  current poll ID and state ready or restricted. Use compact sorted JSON as in the vectors.
- Reject unexpected fields, routes, future frames and mismatched responses.
  Keep only the current poll per route. Show demo-waiting until a valid reply arrives.
- At poll age 5000 ms clear even a cached ready result and show demo-offline.
  Issue a fresh poll to recover. No retry queue or action replay.

Ready means only that a simulated peer answered. All states grant zero permissions.
Pairing, real connectivity, personal data and control are outside this contract.
