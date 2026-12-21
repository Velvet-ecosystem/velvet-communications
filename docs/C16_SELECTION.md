# C16 • One-question memory selection

Selection starts off. Choose Ask with memory on the Android local spoken
screen, or enter a question on iPhone Ask and choose Ask with memory. On
iPhone use Append to question first for dictated text. On Android grant
microphone permission and tap again if prompted. Both paths are separate
from phone commands and ordinary conversation history.

Verify device access and choose a saved enrollment. Select the categories
allowed for this question. Find match reads only those local cards. Review
the suggested value and question and tap Ask once or cancel. Each new
question starts with no categories selected. Use the C15 manual path if
there is no clear match. The reply stays in the private display.

## Selection rules

An explicit category word (including prefer, favourite or favorite) selects
that category only if allowed and present. Multiple category cues stop the
match. Otherwise count distinct shared ASCII letter/digit words of at least
four characters after removing common question words. Require at least two
and a unique highest score. This is an English keyword heuristic. It can
miss synonyms or propose an irrelevant match. Only the chosen card reaches
the C15 model callback after confirmation. No online lookup or embedding
service is used. The C15 input and local model limits still apply.

## SDK

Use MemorySync.ask_matching(question, categories=allowed, owner_active=check,
confirm=review, local_answer=run_local) on one foreground worker. Supply
the current question's explicit category choices. The default is empty.
The C15 trusted callback requirements apply. None means no match or declined
consent. Do not forward the question to another model on failure.

## Physical acceptance

Use synthetic project "Bench wiring" and fact "Copper ring". Check that
"Bench wiring?" suggests only project. Try "Bench wiring copper ring" with
both allowed and verify no match. Exclude project and try "Project copper
ring?" to verify that the fact is not substituted. Cancel authentication,
lock during generation and check that no answer resurfaces. Confirm ordinary
speech, history and tools remain unchanged. Anyone who shares an unlock
credential can authenticate. Close the private screen before lending a phone.
