# C20 • Ask a selected server once

Ordinary Ask, Talk and private card recall stay local. This separate action
sends exactly the entered question plus protocol authentication to a selected
pinned server. That server sees the question and reply. Its operator controls
the model and any model-side logging, plugins or upstream connections. Use a
trusted, local-only backend with logging, forwarding and tools disabled.
Begin with synthetic questions. Never put secrets into this field.

## Owner setup

Use a C6 home-role server on any compatible hardware. Approve the enrollment
and complete [C13](C13_IDENTITY.md) binding. Start a local model service on
127.0.0.1. It must accept POST /v1/chat/completions with model, messages,
stream=false and max_tokens and return choices[0].message with role assistant
and a plain content string. The adapter uses a fixed loopback host, does not
follow redirects, and sends no pairing credentials to the model.

Append these options to the existing pairing_host serve command.

    --offer inference --inference-device "$DEVICE_ID" --local-model "$MODEL_ID" --model-port 8080

Repeat --inference-device for each approved, bound client. The profile-reader
grant is optional for C18 previews. It cannot authorize generation. Restart
without the model and grants to disable. Founder telemetry has no inference
endpoint. The serial bench handles one request at a time. Other clients may
wait while the model runs. The loopback socket timeout is 20 seconds and
mobile clients allow 25 seconds for generation.

## Use and recovery

Under Home device trust open a saved server, select Ask this server once,
verify the ID and question, then select Send once. The server checks the
enrollment before the question is sent, consumes a short-lived single-use
ticket before generation and checks approval again before releasing the
answer. Questions are single line, up to 240 UTF-16 units. Replies are
limited to 4096 UTF-8 bytes. Responses are display-only and excluded from
automatic speech, tools, notes and conversation history.

The SDK equivalent is client.ask_server(question, confirm=review). The
callback receives server ID and question and must explicitly return True.
Only use this call following owner selection. No automatic retry, alternate
server, cloud fallback or durable answer queue is provided. Closing a screen
cannot retract a sent question. After a timeout, the model may still have
processed it. Start a new request only if intentionally repeating the work.

## Bench checks

Verify rejection without a binding, wrong server ID, ticket expiry, replay,
model failure and revocation before delivery. Test the chosen model with a
short synthetic prompt. Compare its received request with that prompt and
the fixed system instruction. Close during generation and verify that no
answer reappears. Disconnect the LAN and confirm normal local Ask still works.
