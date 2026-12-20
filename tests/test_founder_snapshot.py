import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from velvet_communications.founder_snapshot import project, snapshot


def observation():
    return dict(mode="read-only", actuation_granted=False, actuation_performed=False,
                uptime_seconds=12345.75, observed_at=int(time.time()), pid=777,
                memory=dict(total_bytes=300, available_bytes=200),
                disk_root=dict(total_bytes=1000, free_bytes=450),
                receipt_ledger={"private": "never forward"})


class ProjectionTests(unittest.TestCase):
    def test_verified_gateway_only(self):
        response = SimpleNamespace(ok=True, errors=(), output=observation())
        client = Mock()
        client.request_host_telemetry.return_value = response
        with patch.dict(sys.modules, {"services.local_status_client": client}):
            self.assertEqual(snapshot(), b"founder-v1|12345|66|45")
            client.request_host_telemetry.assert_called_once_with(detail="summary")
            response.ok = False
            with self.assertRaises(PermissionError):
                snapshot()
            response.ok = True
            response.errors = ("receipt failed",)
            with self.assertRaises(PermissionError):
                snapshot()

    def test_reject_unsafe_missing_stale_or_invalid(self):
        now = int(time.time())
        for patch_data in [dict(mode="full"), dict(actuation_granted=True),
                           dict(actuation_performed=0), dict(observed_at=now - 6),
                           dict(observed_at=now + 1), dict(uptime_seconds=True),
                           dict(uptime_seconds=float("nan")), dict(uptime_seconds=-1),
                           dict(memory={"available_bytes": None, "total_bytes": 10}),
                           dict(disk_root={"total_bytes": 1, "free_bytes": 2})]:
            with self.assertRaises(ValueError):
                project({**observation(), **patch_data}, now)
