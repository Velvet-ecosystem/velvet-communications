"""C10 opt-in DNS-SD hints and a separate registry of owner-paired services."""
import ipaddress
import re
import secrets
import socket
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Tuple

from .sdk import Client, Endpoint, LinkLost, ProtocolError, Refused

SERVICE = "_velvet._tcp.local."
LIMIT = 32
_LABEL = re.compile(r"v1-(server|founder|module)-([0-9a-f]{12})")
_PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _interface(address):
    ip = ipaddress.IPv4Address(address)
    if str(ip) != address or not any(ip in network for network in _PRIVATE):
        raise ValueError("Select an explicit private LAN IPv4 interface")
    return address


@dataclass(frozen=True, order=True)
class Hint:
    role: str
    code: str

    @property
    def label(self):
        return "v1-" + self.role + "-" + self.code


class _Listener:
    """Only DNS-SD instance labels. Do not resolve or contact advertised endpoints."""
    def __init__(self):
        self.lock = threading.Lock()
        self.hints = set()

    def _change(self, kind, name, present):
        if kind != SERVICE or not isinstance(name, str) or not name.endswith("." + SERVICE):
            return
        match = _LABEL.fullmatch(name[:-(len(SERVICE) + 1)])
        if not match:
            return
        hint = Hint(*match.groups())
        with self.lock:
            if not present:
                self.hints.discard(hint)
            elif len(self.hints) < LIMIT:
                self.hints.add(hint)

    def add_service(self, zc, kind, name):
        self._change(kind, name, True)

    update_service = add_service

    def remove_service(self, zc, kind, name):
        self._change(kind, name, False)

    def snapshot(self):
        with self.lock:
            return tuple(sorted(self.hints))


@contextmanager
def _lan(address):
    _interface(address)
    try:
        from zeroconf import IPVersion, Zeroconf
    except ImportError:
        raise RuntimeError("Install the discovery extra to use DNS-SD") from None
    zc = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
    try:
        yield zc
    finally:
        zc.close()


@contextmanager
def announce(address: str, port: int, role: str):
    """Publish only for the lifetime of this context. The caller owns the service."""
    if role not in ("server", "founder", "module") or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid service role or port")
    hint = Hint(role, secrets.token_hex(6))
    with _lan(address) as zc:
        from zeroconf import ServiceInfo
        info = ServiceInfo(SERVICE, hint.label + "." + SERVICE, port=port,
                           addresses=[socket.inet_aton(address)],
                           server=hint.label + ".local.", properties={})
        zc.register_service(info, allow_name_change=False)
        try:
            yield hint
        finally:
            zc.unregister_service(info)


def browse(address: str, seconds: int = 6) -> Tuple[Hint, ...]:
    """One bounded user-initiated observation. Results have no authority."""
    if type(seconds) is not int or not 1 <= seconds <= 10:
        raise ValueError("Choose a window from 1 through 10 seconds")
    listener = _Listener()
    with _lan(address) as zc:
        from zeroconf import ServiceBrowser
        browser = ServiceBrowser(zc, SERVICE, listener=listener)
        try:
            time.sleep(seconds)
            return listener.snapshot()
        finally:
            browser.cancel()


@dataclass(frozen=True)
class Observation:
    state: str
    offers: Tuple[str, ...] = ()
    checked_at: float = field(default=0, repr=False)


SERVICES = ("storage", "inference", "automation", "media", "jobs", "backup")


@dataclass(frozen=True)
class ServicePlan:
    """An advisory snapshot. A profile is never an execution grant."""
    service: str
    state: str
    candidates: Tuple[Tuple[Endpoint, str], ...] = field(default=(), repr=False)


class Registry:
    """Session-only observations, scoped by verified endpoint and app enrollment.

    Call from one worker. Display observations only. Never make permission decisions
    from an old result. No background work or raw client credentials are retained.
    """
    def __init__(self, *, clock=time.monotonic):
        self._clock = clock
        self._records = {}

    def offline(self):
        """Call on disconnect or lock. Drop all observations without network I/O."""
        self._records.clear()

    def reconnect(self, client: Client) -> Observation:
        """On explicit host selection discard previous services and probe only status."""
        self.offline()
        return self._check(client, False, True)

    def refresh(self, client: Client, *, include_profile=False) -> Observation:
        return self._check(client, include_profile, False)

    def _check(self, client, include_profile, reconnect):
        if type(client) is not Client or type(client.endpoint) is not Endpoint:
            raise TypeError("Refresh requires an independently enrolled SDK client")
        if include_profile and client.endpoint.role != "server":
            raise ValueError("Only server records have a profile")
        key = (client.endpoint, client.device_id)
        self._records.pop(key, None)
        offers = ()
        try:
            try:
                approved = client.approved()
            except LinkLost:
                if not reconnect:
                    raise
                time.sleep(1)
                approved = client.approved()
            state = "approved" if approved else "denied"
            if state == "approved" and include_profile:
                offers = client.profile()
                state = "profile"
        except LinkLost:
            state = "offline"
        except Refused:
            state = "refused"
        except (ProtocolError, OSError):
            state = "unverified"
        if len(self._records) >= LIMIT:
            self._records.pop(next(iter(self._records)))
        result = Observation(state, offers, self._clock())
        self._records[key] = result
        return result

    def records(self):
        """Copy of observations. Expired and clock-invalid readings lose their offers."""
        now = self._clock()
        for key, result in list(self._records.items()):
            if not 0 <= now - result.checked_at < 30:
                self._records[key] = Observation("stale", (), result.checked_at)
        return dict(self._records)

    def plan(self, service, *, local_available, candidates=()):
        """Offline decision over the caller's explicit shortlist for this request."""
        if type(service) is not str or service not in SERVICES or type(local_available) is not bool:
            raise ValueError("Expected a known service and a local availability result")
        if local_available:
            return ServicePlan(service, "local")
        observations = self.records()
        matches = []
        for client in candidates:
            if type(client) is not Client or type(client.endpoint) is not Endpoint:
                raise TypeError("Use enrolled clients only")
            if client.endpoint.role != "server":
                continue
            key = (client.endpoint, client.device_id)
            record = observations.get(key)
            if record and record.state == "profile" and service in record.offers and key not in matches:
                matches.append(key)
        state = "choose" if len(matches) > 1 else "review" if matches else "unavailable"
        return ServicePlan(service, state, tuple(matches))

    def review(self, plan, selected):
        """Explicitly refresh only the selected candidate. Never fail over or run a job."""
        if (type(plan) is not ServicePlan or plan.state not in ("review", "choose")
                or type(selected) is not Client or
                (selected.endpoint, selected.device_id) not in plan.candidates):
            raise ValueError("Select a listed server enrollment")
        def current():
            return self.plan(plan.service, local_available=False, candidates=(selected,))
        if current().state == "unavailable":
            return ServicePlan(plan.service, "unavailable")
        self.refresh(selected, include_profile=True)
        return current()

    def forget(self, client: Client):
        self._records.pop((client.endpoint, client.device_id), None)
