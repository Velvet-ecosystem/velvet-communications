"""Host-local, offline enrollment for status readers. No transport or actuators."""
import hashlib
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

STATUS = "status.read"


def _digest(token):
    if type(token) is not str or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("invalid credential")
    return hashlib.sha256(token.encode("ascii")).digest()


@dataclass(frozen=True)
class Credential:
    device_id: str
    token: str = field(repr=False)


class DeviceTrust:
    """One trusted local directory per host. Expose only redeem and permits to clients."""

    def __init__(self, directory, host, *, clock=time.time):
        if host not in ("founder", "home"):
            raise ValueError("unknown host")
        root = Path(directory)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            raise PermissionError("private owner directory required")
        self._path = root.resolve() / (host + ".sqlite3")
        if self._path.is_symlink():
            raise PermissionError("database link refused")
        self._clock = clock
        self._host = host
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS invites (digest BLOB PRIMARY KEY, issued INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS devices "
                       "(id TEXT PRIMARY KEY, digest BLOB UNIQUE, state TEXT, issued INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS receipts (at INTEGER, event TEXT, device TEXT)")

            db.execute("CREATE TABLE IF NOT EXISTS velvet_bindings "
                       "(device TEXT PRIMARY KEY, identity_id TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS identity_policy "
                       "(slot INTEGER PRIMARY KEY CHECK(slot=1))")

            db.execute("CREATE TABLE IF NOT EXISTS audit_jobs "
                       "(device TEXT PRIMARY KEY, ticket TEXT NOT NULL, state TEXT NOT NULL)")

    def run_audit(self, device, ticket):
        """Run one already-committed request on the serial bench. No input SQL."""
        with self._transaction() as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND state='active'", (device,)).fetchone():
                return
            claimed = db.execute("UPDATE audit_jobs SET state='running' "
                                 "WHERE device=? AND ticket=? AND state='queued'", (device, ticket))
            if claimed.rowcount != 1:
                return
            self._record(db, "action-audit-running", device)
        with self._transaction() as db:
            if not db.execute("SELECT 1 FROM audit_jobs WHERE device=? AND ticket=? AND state='running'",
                              (device, ticket)).fetchone():
                return
            deadline = time.monotonic() + 2
            db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            try:
                result = "ok" if db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",) else "issue"
            except sqlite3.Error:
                result = "failed"
            finally:
                db.set_progress_handler(None, 0)
            db.execute("UPDATE audit_jobs SET state=? WHERE device=? AND ticket=?", (result, device, ticket))
            self._record(db, "action-audit-" + result, device)

    def bind_identity(self, device, identity):
        """Owner console only. Revoke and enroll afresh to change membership."""
        if self._host != "home" or not all(type(v) is str and re.fullmatch(
                "[0-9a-f]{32}", v) for v in (device, identity)):
            raise ValueError("Expected server device and Velvet IDs")
        with self._transaction() as db:
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND state='active'",
                              (device,)).fetchone():
                raise PermissionError("Active enrollment required")
            if db.execute("SELECT 1 FROM velvet_bindings WHERE device=?", (device,)).fetchone():
                raise PermissionError("Already bound")
            db.execute("INSERT OR IGNORE INTO identity_policy VALUES (1)")
            db.execute("INSERT INTO velvet_bindings VALUES (?,?)", (device, identity))
            self._record(db, "identity-bound", device)

    def active_peers(self, key):
        """For an explicitly configured check-in. Membership never goes on the wire."""
        with self._transaction() as db:
            row = db.execute("SELECT d.digest,b.identity_id FROM devices d "
                             "JOIN velvet_bindings b ON d.id=b.device "
                             "WHERE d.id=? AND d.state='active'", (key.device_id,)).fetchone()
            if self._host != "home" or not row or not secrets.compare_digest(row[0], _digest(key.token)):
                raise PermissionError("Check-in unavailable")
            peers = db.execute("SELECT d.id FROM devices d JOIN velvet_bindings b ON d.id=b.device "
                               "WHERE b.identity_id=? AND d.state='active' AND d.id<>?",
                               (row[1], key.device_id)).fetchall()
            self._record(db, "surface-check-in", key.device_id)
            return {peer[0] for peer in peers}

    def identity_for(self, key):
        with self._transaction() as db:
            row = db.execute("SELECT d.digest,b.identity_id FROM devices d "
                             "JOIN velvet_bindings b ON d.id=b.device "
                             "WHERE d.id=? AND d.state='active'", (key.device_id,)).fetchone()
            if not row or not secrets.compare_digest(row[0], _digest(key.token)):
                raise PermissionError("Identity unavailable")
            self._record(db, "identity-read", key.device_id)
            return row[1]

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(str(self._path))
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _record(self, db, event, device=None):
        db.execute("INSERT INTO receipts VALUES (?,?,?)", (int(self._clock()), event, device))

    def server_id(self):
        """Persistent public selector for this registry, independent of IP or hardware."""
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS server_identity "
                       "(slot INTEGER PRIMARY KEY CHECK(slot=1), value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO server_identity VALUES (1,?)", (secrets.token_hex(16),))
            value = db.execute("SELECT value FROM server_identity WHERE slot=1").fetchone()[0]
            if not re.fullmatch("[0-9a-f]{32}", value):
                raise ValueError("invalid server identity")
            return value

    def invite(self):
        """Local owner only. Replace any outstanding invitation."""
        token = secrets.token_hex(32)
        with self._transaction() as db:
            db.execute("DELETE FROM invites")
            db.execute("INSERT INTO invites VALUES (?,?)", (_digest(token), int(self._clock())))
            self._record(db, "invited")
        return token

    def redeem(self, invitation):
        """Return a pending credential once, over the protected enrollment channel."""
        digest = _digest(invitation)
        with self._transaction() as db:
            now = int(self._clock())
            used = db.execute("DELETE FROM invites WHERE digest=? AND ?-issued BETWEEN 0 AND 119",
                              (digest, now))
            if used.rowcount != 1:
                raise PermissionError("invitation unavailable")
            key = Credential(secrets.token_hex(16), secrets.token_hex(32))
            db.execute("INSERT INTO devices VALUES (?,?,'pending',?)",
                       (key.device_id, _digest(key.token), now))
            self._record(db, "pending", key.device_id)
            return key

    def approve_status(self, device_id):
        """Local owner only, after comparing the full pending ID on both screens."""
        with self._transaction() as db:
            result = db.execute("UPDATE devices SET state='active' WHERE id=? AND state='pending' "
                                "AND ?-issued BETWEEN 0 AND 119", (device_id, int(self._clock())))
            if result.rowcount != 1:
                raise PermissionError("no current pending device")
            self._record(db, "approved-status", device_id)

    def revoke(self, device_id):
        """Local owner only. Remove the verifier, retaining the revocation receipt."""
        with self._transaction() as db:
            result = db.execute("DELETE FROM devices WHERE id=?", (device_id,))
            if result.rowcount != 1:
                raise PermissionError("unknown device")
            db.execute("DELETE FROM audit_jobs WHERE device=?", (device_id,))
            db.execute("DELETE FROM velvet_bindings WHERE device=?", (device_id,))
            self._record(db, "revoked", device_id)

    def permits(self, key, capability):
        if type(key) is not Credential or type(key.device_id) is not str or not re.fullmatch(
                "[0-9a-f]{32}", key.device_id):
            return False
        try:
            digest = _digest(key.token)
        except ValueError:
            return False
        with self._transaction() as db:
            row = db.execute("SELECT digest FROM devices WHERE id=? AND state='active'",
                             (key.device_id,)).fetchone()
            if not row or not secrets.compare_digest(row[0], digest):
                return False
            allowed = capability == STATUS
            self._record(db, "status-read" if allowed else "denied", key.device_id)
            return allowed

    def handoff_allowed(self, key, peer, action):
        return bool(self.handoff_scope(key, peer, action))

    def handoff_scope(self, key, peer, action):
        """Authenticate both active records after the relay checks its explicit route."""
        if action not in ("send", "take") or peer == key.device_id:
            return False
        with self._transaction() as db:
            row = db.execute("SELECT digest FROM devices WHERE id=? AND state='active'",
                             (key.device_id,)).fetchone()
            if not row or not secrets.compare_digest(row[0], _digest(key.token)):
                return False
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND state='active'",
                              (peer,)).fetchone():
                return False
            scope = "legacy"
            if db.execute("SELECT 1 FROM identity_policy").fetchone():
                match = db.execute("SELECT a.identity_id FROM velvet_bindings a "
                                   "JOIN velvet_bindings b ON a.identity_id=b.identity_id "
                                   "WHERE a.device=? AND b.device=?", (key.device_id, peer)).fetchone()
                if not match:
                    return False
                scope = match[0]
            self._record(db, "handoff-" + action + "-authorized", key.device_id)
            return scope

    @contextmanager
    def action_session(self, key, action):
        """Serialize the active-device check and fixed action against local revocation."""
        if action not in ("check", "retract", "audit"):
            raise PermissionError("unsupported operation")
        with self._transaction() as db:
            row = db.execute("SELECT digest FROM devices WHERE id=? AND state='active'",
                             (key.device_id,)).fetchone()
            if not row or not secrets.compare_digest(row[0], _digest(key.token)):
                raise PermissionError("device unavailable")

            def record(outcome):
                self._record(db, "action-" + action + "-" + outcome, key.device_id)

            yield db, record

    def devices(self):
        with self._transaction() as db:
            db.execute("DELETE FROM devices WHERE state='pending' AND ?-issued NOT BETWEEN 0 AND 119",
                       (int(self._clock()),))
            return db.execute("SELECT id,state FROM devices ORDER BY rowid").fetchall()

    def receipts(self):
        with self._transaction() as db:
            return db.execute("SELECT at,event,device FROM receipts ORDER BY rowid").fetchall()
