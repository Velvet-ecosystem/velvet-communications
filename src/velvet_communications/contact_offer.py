"""One opt-in contact draft. No phone number, durable queue or delivery claim."""
import re
import threading
import time
from uuid import uuid4

from .device_trust import Credential, STATUS


class ContactOffer:
    def __init__(self, device, clock=time.monotonic):
        if not re.fullmatch("[0-9a-f]{32}", device):
            raise ValueError("expected an approved device ID")
        self.device = device
        self.clock = clock
        self.lock = threading.RLock()
        self._finish("idle")

    def _finish(self, state):
        self.state = state
        self.ticket = self.payload = self.valid = self.started = None

    def offer(self, recipient, alias, message, valid):
        if (not re.fullmatch("[a-z][a-z0-9_-]{0,23}", recipient)
                or not re.fullmatch("[A-Za-z][A-Za-z .'-]{0,17}", alias)
                or not re.fullmatch(r"[A-Za-z .]{1,72}(?:\nGPS at review: [0-9.° NSEW]{1,40})?", message)):
            raise ValueError("unexpected draft format")
        with self.lock:
            if self.ticket or not valid():
                return False
            self.ticket = uuid4().hex
            self.payload = "|".join(("draft1", self.ticket, recipient, alias,
                                     message.replace("°", "~"))).encode("ascii")
            self.valid, self.started = valid, self.clock()
            self.state = "offered"
            return True

    def poll(self):
        with self.lock:
            if self.ticket and not 0 <= self.clock() - self.started < 30:
                self._finish("expired")
            return self.state

    def cancel(self):
        with self.lock:
            if self.ticket:
                self._finish("cancelled")

    def handle(self, registry, operation, raw):
        taking = operation == "draft-take"
        if not taking and operation != "draft-release":
            return 400, b""
        suffix = b"" if taking else rb"\|([0-9a-f]{32})"
        fields = re.fullmatch(rb"([0-9a-f]{32})\|([0-9a-f]{64})" + suffix, raw)
        if not fields:
            return 400, b""
        key = Credential(fields[1].decode("ascii"), fields[2].decode("ascii"))
        if key.device_id != self.device or not registry.permits(key, STATUS):
            return 403, b""
        with self.lock:
            if self.poll() != ("offered" if taking else "taken"):
                return 409, b""
            ticket, valid = self.ticket, self.valid
            if not taking and fields[3].decode("ascii") != ticket:
                return 409, b""
        # Recheck the local contact grant outside the UI lock.
        allowed = valid()
        with self.lock:
            if self.poll() != ("offered" if taking else "taken") or self.ticket != ticket:
                return 409, b""
            if not allowed:
                self._finish("withdrawn")
                return 403, b""
            if taking:
                frame = self.payload
                self.payload = None
                self.state = "taken"
                return 200, frame
            self._finish("released")
            return 200, b"released"
