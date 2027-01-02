# C15 • Ask once about one saved card

Choose Memory → Shared memory cards and verify with the device credential.
Choose the relevant server and category. On Android choose Ask once about saved
card. On iPhone use Private local reply. Review the saved text and enter a
short question. The explicit category choice determines relevance. Ordinary
chat, voice commands and tools do not search these cards.

The mobile paths use a fresh local inference request with JSON fields category,
reference and question. The reference is untrusted. No actions, auto-read,
conversation history, transfer or Notes save are connected to this reply.
Dismiss the answer or leave the app to hide it. Replies can still be incorrect
or echo the selected text. Do not use a card on a shared screen. Device
authentication cannot distinguish users who share an unlock credential.
Local access uses the previously stored copy and does not check live server
revocation. Removing a remote enrollment cannot erase that copy.

Android requires the existing pinned ARM64 model. The entire serialized input
must fit its 240 UTF-16 unit question limit. No card is silently shortened.
iPhone requires an available iOS 26 on-device model. There is no cloud fallback.

## SDK

Use an unlocked C14 MemorySync instance on a single foreground worker.
Pass a trusted owner_active callback that checks the current owner session,
enrollment and guest state. Confirm shows the server, exact card and question
and returns True only for explicit consent. The embedding app must supply a
local_answer(instruction, payload) callback with no tools, logging, network
or history. The SDK cannot enforce the internals of host callbacks.

```python
card = memory.read("project")
if card is not None:
    reply = memory.ask_once(card, "Which prototype is this?",
                            owner_active=is_current_owner,
                            confirm=review_locally,
                            local_answer=run_isolated_local_model)
```

Reject guests before opening the store. Call memory.lock() and discard the
instance on logout or user change. A changed card or inactive session before
or after generation blocks delivery.

## Device acceptance

1. Use distinct synthetic values in two enrollments and all three categories.
   Cancel authentication, then verify no personal card is visible.
2. In airplane mode unlock, choose the project card and ask a short question.
   Check silence even with automatic speech on. Dismiss and check history.
3. Put a command in a synthetic card. Check that no tool or action opens.
4. Background during generation and confirm the reply never reappears.
   Check unavailable models and oversized inputs without network fallback.
