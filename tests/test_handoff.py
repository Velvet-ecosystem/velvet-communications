import base64
import unittest
from unittest.mock import Mock
from velvet_communications.handoff import Handoff


class RelayTests(unittest.TestCase):
    def test_expiration_and_input_limits(self):
        a, b = "a"*32, "b"*32
        now = [0]
        relay = Handoff([a+":"+b], lambda: now[0])
        reg = Mock()
        reg.handoff_scope.return_value = "legacy"
        header = (a+"|"+"c"*64+"|"+b+"|").encode()
        for invalid in (b"x"*45, b"*"*60, base64.b64encode(bytes(2070))):
            self.assertEqual(relay.handle(reg, "send", header+invalid)[0], 400)
        for length in (31, 2069):
            payload = header + base64.b64encode(bytes(length))
            self.assertEqual(relay.handle(reg, "send", payload)[0], 200)
            now[0] += 120
            self.assertEqual(relay.handle(reg, "take", (b+"|"+"d"*64).encode())[0], 403)
            self.assertFalse(relay.pending)

    def test_invalid_routes(self):
        for route in ("*", "a"*32+":"+"a"*32, "malformed"):
            self.assertRaises(ValueError, Handoff, [route])

    def test_expired_item_cannot_be_requeued_immediately(self):
        a, b = "a"*32, "b"*32
        now = [0]
        relay = Handoff([a+":"+b], lambda: now[0])
        reg = Mock()
        reg.handoff_scope.return_value = "legacy"
        body = (a+"|"+"c"*64+"|"+b+"|").encode() + base64.b64encode(bytes(72))
        self.assertEqual(relay.handle(reg, "send", body)[0], 200)
        now[0] = 120
        self.assertEqual(relay.handle(reg, "send", body)[0], 409)
        self.assertFalse(relay.pending)
        now[0] = 600
        relay.expire()
        self.assertFalse(relay.recent)
