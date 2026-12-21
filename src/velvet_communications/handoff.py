"""Single-use, direction-specific encrypted exchange relay for the serial bench."""
import base64
import hashlib
import re
import secrets
import time

from .device_trust import Credential


class Handoff:
    def __init__(self, routes, clock=time.monotonic, *, require_identity=False):
        self.require_identity = require_identity
        self.routes = set()
        for route in routes:
            if not re.fullmatch("[0-9a-f]{32}:[0-9a-f]{32}", route):
                raise ValueError("expected sender:recipient")
            pair = tuple(route.split(":"))
            if pair[0] == pair[1]:
                raise ValueError("self handoff refused")
            self.routes.add(pair)
        self.clock = clock
        self.pending = {}
        self.recent = {}

    def expire(self):
        now = self.clock()
        for digest, deadline in list(self.recent.items()):
            if now >= deadline:
                del self.recent[digest]
        for recipient, (_, deadline, _, _) in list(self.pending.items()):
            if now >= deadline:
                del self.pending[recipient]

    def handle(self, registry, action, raw):
        self.expire()
        if not re.fullmatch(rb"[0-9a-f]{32}[|][0-9a-f]{64}", raw[:97]):
            return 400, b""
        key = Credential(*raw[:97].decode("ascii").split("|"))
        if action == "send":
            if not re.fullmatch(rb"[|][0-9a-f]{32}[|][A-Za-z0-9+/]{40,2800}={0,2}", raw[97:]):
                return 400, b""
            recipient = raw[98:130].decode("ascii")
            data = raw[131:]
            try:
                box = base64.b64decode(data, validate=True)
            except ValueError:
                return 400, b""
            if not 31 <= len(box) <= 2069 or base64.b64encode(box) != data:
                return 400, b""
            sender = key.device_id
            if (sender, recipient) not in self.routes:
                return 403, b""
            scope = registry.handoff_scope(key, recipient, action)
            if not scope or (self.require_identity and scope == "legacy"):
                return 403, b""
            digest = hashlib.sha256(box).digest()
            if recipient in self.pending or digest in self.recent:
                return 409, b""
            if len(self.recent) >= 4096:
                return 503, b""
            self.recent[digest] = self.clock() + 600
            self.pending[recipient] = (sender, self.clock() + 120, data, (secrets.token_hex(16), scope))
            return 200, b"queued"
        if action != "take" or len(raw) != 97:
            return 400, b""
        recipient = key.device_id
        item = self.pending.get(recipient)
        if not item:
            return 403, b""
        sender, deadline, data, (_, original_scope) = item
        if (sender, recipient) not in self.routes:
            return 403, b""
        scope = registry.handoff_scope(key, sender, action)
        if not scope or scope != original_scope or (self.require_identity and scope == "legacy"):
            return 403, b""
        del self.pending[recipient]
        if self.clock() >= deadline:
            return 403, b""
        return 200, sender.encode("ascii") + b"|" + data
