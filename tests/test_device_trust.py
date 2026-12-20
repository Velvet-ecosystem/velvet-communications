from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from velvet_communications.device_trust import Credential, DeviceTrust, STATUS


class TrustTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = 500
        self.host = DeviceTrust(self.root, "founder", clock=lambda: self.now)

    def enroll(self):
        key = self.host.redeem(self.host.invite())
        self.host.approve_status(key.device_id)
        return key

    def test_owner_only_transition(self):
        key = self.host.redeem(self.host.invite())
        self.assertEqual(self.host.devices(), [(key.device_id, "pending")])
        self.assertFalse(self.host.permits(key, STATUS))
        self.host.approve_status(key.device_id)
        self.assertTrue(self.host.permits(key, STATUS))
        for scope in ("control", "memory.read", "status.write", "*", None):
            self.assertFalse(self.host.permits(key, scope))
        self.assertRaises(PermissionError, self.host.approve_status, key.device_id)

    def test_expiry_and_replacement(self):
        old = self.host.invite()
        new = self.host.invite()
        self.assertRaises(PermissionError, self.host.redeem, old)
        self.now += 120
        self.assertRaises(PermissionError, self.host.redeem, new)
        key = self.host.redeem(self.host.invite())
        self.now += 120
        self.assertRaises(PermissionError, self.host.approve_status, key.device_id)
        self.assertEqual(self.host.devices(), [])

    def test_race(self):
        code = self.host.invite()
        def attempt(_):
            try:
                return bool(self.host.redeem(code))
            except PermissionError:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(4))), 1)

    def test_persistence_and_isolation(self):
        first, second = self.enroll(), self.enroll()
        other = DeviceTrust(self.root, "home")
        self.assertFalse(other.permits(first, STATUS))
        self.assertFalse(self.host.permits(Credential(first.device_id, second.token), STATUS))
        self.assertFalse(self.host.permits(Credential(first.device_id, "bad"), STATUS))
        self.assertTrue(DeviceTrust(self.root, "founder").permits(first, STATUS))
        self.host.revoke(first.device_id)
        self.assertFalse(DeviceTrust(self.root, "founder").permits(first, STATUS))
        self.assertTrue(self.host.permits(second, STATUS))
        self.assertRaises(PermissionError, self.host.approve_status, first.device_id)

    def test_private_records(self):
        code = self.host.invite()
        key = self.host.redeem(code)
        self.host.revoke(key.device_id)
        rows = self.host.receipts()
        self.assertEqual([r[1] for r in rows], ["invited", "pending", "revoked"])
        for secret in (code, key.token):
            self.assertNotIn(secret, repr((key, rows)))
            self.assertNotIn(secret.encode(), (self.root / "founder.sqlite3").read_bytes())

    def test_permissions(self):
        folder = self.root / "shared"
        folder.mkdir()
        folder.chmod(0o755)
        self.assertRaises(PermissionError, DeviceTrust, folder, "home")
