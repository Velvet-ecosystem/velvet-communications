"""Single-device, in-memory rehearsal for a dedicated Founder HTTPS bench."""
import re
import threading
import time
from uuid import uuid4

from .device_trust import Credential, STATUS


class PracticeSlot:
    def __init__(self, device, clock=time.monotonic):
        if not re.fullmatch("[0-9a-f]{32}", device):
            raise ValueError("select one Founder device")
        self.device = device
        self.clock = clock
        self.lock = threading.RLock()
        self._finish("idle")

    def _finish(self, state):
        self._state = state
        self._id = None
        self._start = None

    def poll(self):
        with self.lock:
            if self._id and not 0 <= self.clock() - self._start < 10:
                self._finish("unconfirmed" if self._state == "collected" else "timeout")
            return self._state

    def start(self):
        with self.lock:
            self.poll()
            if self._id:
                return False
            self._id = uuid4().hex
            self._start = self.clock()
            self._state = "waiting"
            return True

    def cancel(self):
        with self.lock:
            self.poll()
            if self._id:
                self._finish("cancelled")

    def check_access(self, registry):
        if self.poll() in ("waiting", "collected"):
            if (self.device, "active") not in registry.devices():
                with self.lock:
                    if self._id:
                        self._finish("revoked")

    def handle(self, registry, operation, raw):
        suffix = b"" if operation == "practice-take" else (
            rb"\|([0-9a-f]{32})\|(declined|unavailable|dialer_preview)")
        match = re.fullmatch(rb"([0-9a-f]{32})\|([0-9a-f]{64})" + suffix, raw)
        if not match:
            return 400, b""
        key = Credential(match[1].decode("ascii"), match[2].decode("ascii"))
        if key.device_id != self.device or not registry.permits(key, STATUS):
            return 403, b""
        with self.lock:
            state = self.poll()
            if operation == "practice-take":
                if state != "waiting":
                    return 409, b""
                self._state = "collected"
                return 200, b"preview_only|" + self._id.encode("ascii")
            if state != "collected" or match[3].decode("ascii") != self._id:
                return 409, b""
            self._finish(match[4].decode("ascii"))
            return 200, b"recorded"
