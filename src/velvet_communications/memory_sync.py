"""Explicit single-card sync. Keep one instance per unlocked enrollment."""
import base64
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .sdk import Client, ProtocolError
from .sdk_handoff import Exchange, Pickup, _context

CATEGORIES = ("preference", "fact", "project")


def _route(server, sender, recipient):
    _context(server, sender, recipient)
    return f"velvet-c14:{server}:{sender}:{recipient}".encode("ascii")


@dataclass(frozen=True, repr=False)
class Card:
    category: str
    value: str

    def __post_init__(self):
        if self.category not in CATEGORIES:
            raise ValueError("Unsupported category")
        Exchange(self.category, self.value)


@dataclass(frozen=True, repr=False)
class Review:
    sender: str
    incoming: Card
    local: object


class MemorySync:
    def __init__(self, client: Client):
        self._server = client._server()
        self._client = client
        self._cards = {}
        self.discard()

    def discard(self):
        self._pickup = self._review = None

    def lock(self):
        self.discard()
        self._cards.clear()

    def save(self, card, *, expected):
        if type(card) is not Card or self._cards.get(card.category) is not expected:
            raise ValueError("Invalid card or stale review")
        self._cards[card.category] = card

    def read(self, category):
        return self._cards.get(category)

    def share(self, recipient, card, *, confirm):
        client = self._client
        route = _route(self._server, client.device_id, recipient)
        if type(card) is not Card or self.read(card.category) is not card:
            raise ValueError("Select a saved card")
        if confirm(self._server, recipient, card) is not True:
            return None
        if self.read(card.category) is not card:
            raise ValueError("Card changed")
        key = AESGCM.generate_key(bit_length=128)
        nonce = secrets.token_bytes(12)
        plain = (card.category + "\n" + card.value).encode("utf-8")
        box = nonce + AESGCM(key).encrypt(nonce, plain, route)
        payload = recipient + "|" + base64.b64encode(box).decode("ascii")
        if client._request("memory-send", payload) != "queued":
            raise ProtocolError("Unconfirmed transfer")
        return key.hex()

    def receive(self, sender):
        self.discard()
        route = _route(self._server, sender, self._client.device_id)
        raw = self._client._request("memory-take", limit=2793)
        try:
            peer, encoded = raw.split("|")
            box = base64.b64decode(encoded, validate=True)
            if peer != sender or not 31 <= len(box) <= 2069:
                raise ValueError()
        except ValueError:
            raise ProtocolError("Unexpected memory transfer") from None
        self._pickup = Pickup(peer, route, box)

    def preview(self, code):
        self._review = None
        if self._pickup is None:
            raise ProtocolError("No pending memory")
        pair = self._pickup.preview(code)
        card = Card(pair.question, pair.answer)
        self._review = Review(self._pickup.sender, card, self.read(card.category))
        return self._review

    def apply(self, review, *, replace=False):
        if review is None or review is not self._review:
            raise ValueError("Preview required")
        self.discard()
        if replace is not True:
            return False
        self.save(review.incoming, expected=review.local)
        return True
