"""Minimal C5 projection of a successful local Court observation."""
import time


def _percentage(group, field):
    total = group["total_bytes"]
    amount = group[field]
    if type(total) is not int or type(amount) is not int or not 0 <= amount <= total or total == 0:
        raise ValueError("invalid host counters")
    return amount * 100 // total


def snapshot():
    # Runtime is an optional, separately provisioned local dependency.
    # Never fall back to a direct executor call or host file reads.
    from services.local_status_client import request_host_telemetry

    result = request_host_telemetry(detail="summary")
    if result.ok is not True or result.errors:
        raise PermissionError("observation unavailable")
    return project(result.output, int(time.time()))


def project(data, now):
    if (type(data) is not dict or data.get("mode") != "read-only"
            or data.get("actuation_granted") is not False
            or data.get("actuation_performed") is not False):
        raise ValueError("unexpected observation")
    observed = data["observed_at"]
    uptime = data["uptime_seconds"]
    if type(observed) is not int or not 0 <= now - observed <= 5:
        raise ValueError("stale observation")
    if type(uptime) not in (int, float) or not 0 <= uptime < 10**10:
        raise ValueError("invalid uptime")
    ram = _percentage(data["memory"], "available_bytes")
    free = _percentage(data["disk_root"], "free_bytes")
    return f"founder-v1|{int(uptime)}|{ram}|{free}".encode("ascii")
