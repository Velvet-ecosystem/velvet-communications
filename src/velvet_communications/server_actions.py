"""C8 fixed actions for the serial C6 bench. No dynamic dispatch or shell."""
import re
import secrets
import time

from .device_trust import Credential


class ServerActions:
    def __init__(self, role, grants, clock=time.monotonic):
        self.grants = set()
        for grant in grants:
            if role != "home" or not re.fullmatch("[0-9a-f]{32}:(check|retract)", grant):
                raise ValueError("expected server device ID and explicit action")
            self.grants.add(tuple(grant.split(":")))
        self.clock = clock
        self.pending = {}

    def expire(self):
        now = self.clock()
        for device, proposal in list(self.pending.items()):
            if proposal[0] <= now:
                del self.pending[device]

    def handle(self, registry, relay, route, raw):
        if route not in ("review-check", "review-retract", "run-check", "run-retract"):
            return 400, b""
        stage, action = route.split("-")
        pattern = rb"[0-9a-f]{32}[|][0-9a-f]{64}"
        if stage == "run":
            pattern += rb"[|][0-9a-f]{32}"
        if not re.fullmatch(pattern, raw):
            return 400, b""
        device, token, *ticket = raw.decode("ascii").split("|")
        if (device, action) not in self.grants:
            return 403, b""
        self.expire()
        relay.expire()
        try:
            with registry.action_session(Credential(device, token), action) as (db, record):
                if stage == "review":
                    self.pending.pop(device, None)
                    peer, item_id = "-", None
                    if action == "retract":
                        for recipient in reversed(relay.pending):
                            sender, _, _, ident = relay.pending[recipient]
                            if sender == device:
                                peer, item_id = recipient, ident
                                break
                        if item_id is None:
                            record("empty")
                            return 409, b""
                    nonce = secrets.token_hex(16)
                    self.pending[device] = (self.clock() + 30, action, nonce, peer, item_id)
                    record("review")
                    return 200, f"{action}|{nonce}|{peer}".encode("ascii")

                proposal = self.pending.get(device)
                if (not proposal or proposal[1] != action or
                        not secrets.compare_digest(proposal[2], ticket[0])):
                    record("rejected")
                    return 409, b""
                deadline, _, _, peer, item_id = self.pending.pop(device)
                if self.clock() >= deadline:
                    record("expired")
                    return 409, b""
                if action == "check":
                    # Limit CPU work on large registries. Never return SQLite diagnostics.
                    end = self.clock() + 2
                    db.set_progress_handler(lambda: int(self.clock() >= end), 1000)
                    try:
                        healthy = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
                    finally:
                        db.set_progress_handler(None, 0)
                    record("ok" if healthy else "issue")
                    return 200, b"check-ok" if healthy else b"check-issue"

                relay.expire()
                item = relay.pending.get(peer)
                if not item or item[0] != device or item[3] != item_id:
                    record("gone")
                    return 409, b""
                del relay.pending[peer]
                record("removed")
                return 200, b"retracted"
        except PermissionError:
            return 403, b""
