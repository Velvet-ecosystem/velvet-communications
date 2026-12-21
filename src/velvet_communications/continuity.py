"""Owner-operated conversation context for Founder or server-side SDK surfaces."""
import hashlib
import time

from .sdk import Client, ProtocolError
from .sdk_handoff import Exchange, send, take, _context


class ConversationSession:
    """One foreground worker, one enrollment. Keep private history outside this object."""

    def __init__(self, client: Client, *, clock=time.monotonic):
        if type(client) is not Client:
            raise TypeError("Expected a paired server client")
        client._server()
        self._client = client
        self._clock = clock
        self._seen = set()
        self.lock()

    def lock(self):
        self.current = None
        self.discard()

    def discard(self):
        self._pickup = self._preview = self._started = None

    def share(self, recipient, turn, *, confirm):
        """Confirm one explicit exchange locally. Never retry or fetch a transcript."""
        client = self._client
        _context(client._server(), client.device_id, recipient)
        if type(turn) is not Exchange:
            raise TypeError("Select a single exchange")
        if confirm(client._server(), recipient, turn) is not True:
            return None
        return send(client, recipient, turn)

    def receive(self, expected_sender):
        """Consumes the next item even if the sender comparison fails."""
        self.discard()
        client = self._client
        _context(client._server(), expected_sender, client.device_id)
        if len(self._seen) >= 256:
            raise ProtocolError("Session full")
        item = take(client)
        if item.sender != expected_sender:
            raise ProtocolError("Unexpected sender")
        digest = hashlib.sha256(item._box).digest()
        if digest in self._seen:
            raise ProtocolError("Already received")
        self._seen.add(digest)
        self._pickup = item
        self._started = self._clock()

    def _check(self):
        if self._pickup is None or not 0 <= self._clock() - self._started < 120:
            self.discard()
            raise ProtocolError("No active handoff")

    def preview(self, code):
        self._check()
        self._preview = None
        self._preview = self._pickup.preview(code)
        return self._preview

    def resume(self, preview, *, confirmed):
        """Only accept the exact preview displayed in this session."""
        self._check()
        if confirmed is not True:
            self.discard()
            return False
        if preview is None or preview is not self._preview:
            raise ProtocolError("Preview required")
        self.current = preview
        self.discard()
        return True
