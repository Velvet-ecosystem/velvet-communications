"""C9 developer preview. One explicitly paired application per client."""
import hashlib
import http.client
import ipaddress
import re
import secrets
import socket
import ssl
from dataclasses import dataclass, field
from typing import Callable, Optional, Tuple


class ProtocolError(Exception):
    """Peer response or transport could not be verified."""


class LinkLost(ProtocolError):
    """Transient network failure. The outcome of any write remains unknown."""


class Refused(ProtocolError):
    def __init__(self, status):
        self.status = status
        super().__init__("Host refused request (HTTP %d)" % status)


def _hex(value, size=32):
    return type(value) is str and len(value) == size and re.fullmatch("[0-9a-f]+", value) is not None


@dataclass(frozen=True)
class Endpoint:
    address: str
    port: int
    pin: str
    role: str
    server_id: Optional[str] = None
    cafile: Optional[str] = field(default=None, repr=False)

    def __post_init__(self):
        ip = ipaddress.IPv4Address(self.address)
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.1/32")
        if str(ip) != self.address or not any(ip in ipaddress.ip_network(n) for n in networks):
            raise ValueError("Expected a private IPv4 address or local test loopback")
        if type(self.port) is not int or not 1 <= self.port <= 65535 or not _hex(self.pin, 64):
            raise ValueError("Invalid port or certificate pin")
        if self.role == "server":
            if not _hex(self.server_id):
                raise ValueError("Server ID required")
        elif self.role not in ("home", "founder") or self.server_id is not None:
            raise ValueError("Invalid host role")

    def _post(self, operation, body, limit=97):
        route = self.role if self.server_id is None else "server/" + self.server_id
        path = "/v1/pair/" + route + "/" + operation
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if self.cafile is None:
            context.load_default_certs()
        else:
            context.load_verify_locations(cafile=self.cafile)
        conn = http.client.HTTPSConnection(self.address, self.port, timeout=25 if operation == "infer" else 5, context=context)
        conn.auto_open = 0
        try:
            conn.connect()
            leaf = conn.sock.getpeercert(binary_form=True)
            if not secrets.compare_digest(hashlib.sha256(leaf).hexdigest(), self.pin):
                raise ProtocolError("Certificate pin mismatch")
            conn.request("POST", path, body.encode("ascii"),
                         {"Content-Type": "text/plain", "Cache-Control": "no-store", "Connection": "close"})
            response = conn.getresponse()
            if response.status != 200:
                raise Refused(response.status)
            if (response.getheader("Content-Type") != "text/plain" or
                    response.getheader("Transfer-Encoding") is not None or
                    response.getheader("Content-Encoding") is not None or
                    response.length is None or not 0 < response.length <= limit):
                raise ProtocolError("Invalid response framing")
            length = response.length
            data = response.read(length)
            if len(data) != length:
                raise ProtocolError("Incomplete response")
            return data.decode("ascii")
        except (socket.timeout, TimeoutError, ConnectionError):
            raise LinkLost("Connection interrupted") from None
        except (OSError, http.client.HTTPException, UnicodeError):
            raise ProtocolError("Unverified connection or incomplete reply") from None
        finally:
            conn.close()

    def enroll(self, invitation: str) -> "Client":
        if not _hex(invitation, 64):
            raise ValueError("Invalid invitation")
        fields = self._post("redeem", invitation).split("|")
        if len(fields) != 2 or not _hex(fields[0]) or not _hex(fields[1], 64) or fields[1] == invitation:
            raise ProtocolError("Invalid enrollment response")
        return Client(self, fields[0], fields[1])


@dataclass(frozen=True)
class Reading:
    uptime_seconds: int
    available_ram_percent: int
    free_disk_percent: int


@dataclass(frozen=True)
class Review:
    server_id: str
    action: str
    recipient: Optional[str]


@dataclass(frozen=True)
class AuditResult:
    job_id: str
    state: str

    @classmethod
    def parse(cls, raw, expected=None):
        parts = raw.split("|")
        if (len(parts) != 3 or parts[0] != "audit" or not _hex(parts[1]) or
                (expected is not None and parts[1] != expected) or
                parts[2] not in ("queued", "running", "ok", "issue", "failed", "interrupted")):
            raise ProtocolError("Invalid audit result")
        return cls(parts[1], parts[2])


@dataclass(frozen=True)
class Client:
    endpoint: Endpoint
    device_id: str
    token: str = field(repr=False)

    def __post_init__(self):
        if not _hex(self.device_id) or not _hex(self.token, 64):
            raise ValueError("Invalid application credential")

    def _request(self, operation, extra=None, limit=97):
        body = self.device_id + "|" + self.token
        if extra is not None:
            body += "|" + extra
        return self.endpoint._post(operation, body, limit)

    def _server(self):
        if self.endpoint.role != "server":
            raise ValueError("Requires a verified server endpoint")
        return self.endpoint.server_id

    def approved(self) -> bool:
        reply = self._request("status")
        if reply not in ("approved", "denied"):
            raise ProtocolError("Unrecognized approval response")
        return reply == "approved"

    def velvet_identity(self) -> str:
        """Read only this enrollment's owner-assigned identifier. Never a credential."""
        server = self._server()
        parts = self._request("identity").split("|")
        if len(parts) != 3 or parts[:2] != ["velvet-v1", server] or not _hex(parts[2]):
            raise ProtocolError("Invalid identity response")
        return parts[2]

    def check_in(self):
        """Publish this role for 30 seconds and return a point-in-time snapshot."""
        server = self._server()
        fields = self._request("check-in", limit=256).split("|")
        if len(fields) != 4 or fields[:2] != ["aware-v1", server]:
            raise ProtocolError("Invalid check-in")
        roles = () if fields[3] == "-" else tuple(fields[3].split(","))
        if len(roles) > 15 or tuple(sorted(roles)) != roles or any(
                role not in ("android", "iphone", "founder", "home", "module", "server") for role in roles):
            raise ProtocolError("Invalid surface list")
        return Awareness(roles, None if fields[2] == "?" else self._offers(fields[2]))

    def profile(self) -> Tuple[str, ...]:
        server = self._server()
        parts = self._request("profile").split("|")
        if len(parts) != 3 or parts[:2] != ["server-v1", server]:
            raise ProtocolError("Profile identity mismatch")
        return self._offers(parts[2])

    @staticmethod
    def _offers(raw):
        if raw == "-":
            return ()
        names = tuple(raw.split(","))
        known = ("storage", "inference", "automation", "media", "jobs", "backup")
        if names != tuple(name for name in known if name in names):
            raise ProtocolError("Invalid service list")
        return names

    def snapshot(self) -> Reading:
        if self.endpoint.role != "founder":
            raise ValueError("Requires Founder")
        reply = self._request("snapshot")
        if not re.fullmatch(r"founder-v1[|](0|[1-9][0-9]{0,9})([|](0|[1-9][0-9]?|100)){2}", reply):
            raise ProtocolError("Invalid Founder reading")
        return Reading(*map(int, reply.split("|")[1:]))

    def _action(self, name, confirm):
        server = self._server()
        if not callable(confirm):
            raise TypeError("Require an interactive confirmation callback")
        fields = self._request("review-" + name).split("|")
        if (len(fields) != 3 or fields[0] != name or not _hex(fields[1]) or
                (fields[2] != "-" if name == "check" else not _hex(fields[2]))):
            raise ProtocolError("Invalid review")
        review = Review(server, name, None if name == "check" else fields[2])
        if confirm(review) is not True:
            return None
        result = self._request("run-" + name, fields[1])
        expected = ("check-ok", "check-issue") if name == "check" else ("retracted",)
        if result not in expected:
            raise ProtocolError("Unconfirmed action result")
        return result

    def ask_server(self, question, *, confirm):
        """Explicit single question. No conversation state, retries or fallback."""
        from .inference import encode_text, decode_text
        server = self._server()
        encoded = encode_text(question)
        if confirm(server, question) is not True:
            return None
        fields = self._request("prepare-inference").split("|")
        if len(fields) != 3 or fields[:2] != ["infer-v1", server] or not _hex(fields[2]):
            raise ProtocolError("Invalid inference review")
        ticket = fields[2]
        result = self._request("infer", ticket + "|" + encoded, limit=5507).split("|")
        if len(result) != 3 or result[:2] != ["answer-v1", ticket]:
            raise ProtocolError("Unconfirmed answer")
        try:
            return decode_text(result[2], answer=True)
        except ValueError:
            raise ProtocolError("Invalid answer") from None

    def submit_audit(self, confirm):
        """Confirm(server ID, job ID) must return True. Retain the ID before sending."""
        server = self._server()
        fields = self._request("review-audit").split("|")
        if len(fields) != 3 or fields[0] != "audit" or not _hex(fields[1]) or fields[2] != "-":
            raise ProtocolError("Invalid audit review")
        if confirm(server, fields[1]) is not True:
            return None
        return AuditResult.parse(self._request("run-audit", fields[1]), fields[1])

    def latest_audit(self, expected=None):
        self._server()
        raw = self._request("latest-audit")
        if raw == "none" and expected is None:
            return None
        return AuditResult.parse(raw, expected)

    def check_database(self, confirm: Callable[[Review], bool]) -> Optional[str]:
        return self._action("check", confirm)

    def retract_latest(self, confirm: Callable[[Review], bool]) -> Optional[str]:
        return self._action("retract", confirm)


@dataclass(frozen=True)
class Awareness:
    recent_roles: Tuple[str, ...]
    offers: Optional[Tuple[str, ...]]
