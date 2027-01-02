"""C8 fixed actions for the serial C6 bench. No dynamic dispatch or shell."""
import re
import secrets
import sqlite3
import time

from .device_trust import Credential


class ServerActions:
    def __init__(self, role, grants, clock=time.monotonic):
        self.grants = set()
        for grant in grants:
            if role != "home" or not re.fullmatch("[0-9a-f]{32}:(check|retract|audit)", grant):
                raise ValueError("expected server device ID and explicit action")
            self.grants.add(tuple(grant.split(":")))
        self.clock = clock
        self.pending = {}
        self.queue = {}

    def tick(self, registry):
        if not self.queue:
            return
        device = next(iter(self.queue))
        ticket = self.queue.pop(device)
        if (device, "audit") in self.grants:
            try:
                registry.run_audit(device, ticket)
            except sqlite3.Error:
                # Never retry an uncertain execution. The next read reports interruption.
                return

    def _status(self, db, device):
        row = db.execute("SELECT ticket,state FROM audit_jobs WHERE device=?", (device,)).fetchone()
        if not row:
            return None
        ticket, state = row
        if state in ("queued", "running") and self.queue.get(device) != ticket:
            state = "interrupted"
        return ticket, state

    @staticmethod
    def _reply(ticket, state):
        return 200, f"audit|{ticket}|{state}".encode("ascii")

    def expire(self):
        now = self.clock()
        for device, proposal in list(self.pending.items()):
            if proposal[0] <= now:
                del self.pending[device]

    def handle(self, registry, relay, route, raw):
        if route not in ("review-check", "review-retract", "run-check", "run-retract",
                         "review-audit", "run-audit", "latest-audit"):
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
                if action == "audit":
                    last = self._status(db, device)
                    if stage == "latest":
                        return self._reply(*last) if last else (200, b"none")
                    if last and stage == "run" and last[0] == ticket[0]:
                        return self._reply(*last)
                    if last and last[1] in ("queued", "running"):
                        return 409, b""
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
                if action == "audit":
                    db.execute("INSERT OR REPLACE INTO audit_jobs VALUES (?,?,'queued')",
                               (device, ticket[0]))
                    record("queued")
                    self.queue[device] = ticket[0]
                    return self._reply(ticket[0], "queued")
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
