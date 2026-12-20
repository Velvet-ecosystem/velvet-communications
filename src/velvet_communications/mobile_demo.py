"""In-memory C1/C2 status exchange. No transport or authority."""
import json
from typing import Optional

from .contracts import SCHEMA, V2VEnvelope

CLIENTS = ("demo-android", "demo-ios")
DEVICES = ("demo-founder", "demo-home")
QUERY = "velvet.demo.status.query.v1"
STATUS = "velvet.demo.status.reply.v1"
TTL_MS = 5000


def _frame(source, target, kind, tick, data):
    return V2VEnvelope(
        source_peer_id=source, destination_peer_id=target,
        message_id=f"{source}:{target}:{tick}", payload_type=kind,
        created_at_ms=tick, ttl_ms=TTL_MS, hop_limit=1,
        payload=json.dumps(data, sort_keys=True, separators=(",", ":")).encode(),
    )


def query(client: str, device: str, tick: int) -> V2VEnvelope:
    if client not in CLIENTS or device not in DEVICES:
        raise ValueError("unknown demo route")
    if type(tick) is not int or not 0 <= tick < 2**53:
        raise ValueError("invalid demo clock")
    return _frame(client, device, QUERY, tick, {"simulation": True})


def _check(request, now):
    expected = query(request.source_peer_id, request.destination_peer_id,
                     request.created_at_ms)
    if request != expected or request.schema != SCHEMA:
        raise ValueError("unexpected demo request")
    if type(now) is not int or now < request.created_at_ms or now >= 2**53:
        raise ValueError("invalid demo time")


def reply(request: V2VEnvelope, now: int, state: str = "ready") -> Optional[V2VEnvelope]:
    _check(request, now)
    if state not in ("ready", "restricted", "offline"):
        raise ValueError("unknown demo state")
    if state == "offline" or request.is_expired(now):
        return None
    return _frame(request.destination_peer_id, request.source_peer_id, STATUS, now,
                  {"simulation": True, "request_id": request.message_id, "state": state})


def display(request: V2VEnvelope, response: Optional[V2VEnvelope], now: int) -> str:
    """Evaluate a single outstanding poll against the shared simulation clock."""
    _check(request, now)
    if request.is_expired(now):
        return "demo-offline"
    if response is None:
        return "demo-waiting"
    if response.created_at_ms <= now:
        for state in ("ready", "restricted"):
            if response == reply(request, response.created_at_ms, state):
                return "demo-" + state
    raise ValueError("unmatched or invalid demo reply")


def examples():
    for client in CLIENTS:
        for device in DEVICES:
            for state in ("ready", "restricted", "offline"):
                poll = query(client, device, 1000)
                result = reply(poll, 1100, state)
                now = 6000 if result is None else 1100
                yield {"client": client, "device": device, "poll_ms": 1000,
                       "reply_ms": None if result is None else 1100, "now_ms": now,
                       "query": poll.payload.decode(),
                       "reply": None if result is None else result.payload.decode(),
                       "display": display(poll, result, now)}


if __name__ == "__main__":
    print(json.dumps(list(examples()), indent=2))
