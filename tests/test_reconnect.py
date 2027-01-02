import ssl
import unittest
from unittest.mock import patch

from velvet_communications.discovery import Registry
from velvet_communications.sdk import Client, Endpoint, LinkLost, ProtocolError, Refused


class ReconnectTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry()
        self.client = Client(Endpoint("10.0.0.2", 8744, "a"*64, "server", "b"*32),
                             "c"*32, "d"*64)

    def test_switch_same_ip_different_identity(self):
        other = Client(Endpoint("10.0.0.2", 8744, "e"*64, "server", "f"*32),
                       "1"*32, "2"*64)
        with patch.object(Client, "approved", return_value=True), patch.object(
                Client, "profile", return_value=("read",)):
            self.registry.refresh(self.client, include_profile=True)
        with patch.object(Endpoint, "_post", autospec=True, return_value="denied") as post:
            self.assertEqual(self.registry.reconnect(other).state, "denied")
            post.assert_called_once_with(other.endpoint, "status", other.device_id+"|"+other.token, 97)
        self.assertEqual(list(self.registry.records()), [(other.endpoint, other.device_id)])
        self.registry.offline()
        self.assertEqual(self.registry.records(), {})

    @patch("velvet_communications.discovery.time.sleep")
    def test_recovery_once(self, sleep):
        with patch.object(Client, "approved", autospec=True, side_effect=[LinkLost(), True]) as probe:
            result = self.registry.reconnect(self.client)
            self.assertEqual(result.state, "approved")
            self.assertFalse(result.offers)
            self.assertEqual([c.args[0] for c in probe.call_args_list], [self.client]*2)
            sleep.assert_called_once_with(1)

    @patch("velvet_communications.discovery.time.sleep")
    def test_outage_stops(self, sleep):
        with patch.object(Client, "approved", side_effect=LinkLost()) as probe:
            self.assertEqual(self.registry.reconnect(self.client).state, "offline")
            self.assertEqual(probe.call_count, 2)
            self.assertEqual(self.registry.refresh(self.client).state, "offline")
            self.assertEqual(probe.call_count, 3)

    def test_no_retry_on_protocol_or_refusal(self):
        for error in [ProtocolError(), Refused(403)]:
            with patch.object(Client, "approved", side_effect=error) as probe:
                self.assertFalse(self.registry.reconnect(self.client).offers)
                probe.assert_called_once()

    def test_tls_failure_is_terminal(self):
        with patch("http.client.HTTPSConnection.connect", side_effect=ssl.SSLError()) as connect:
            self.assertEqual(self.registry.reconnect(self.client).state, "unverified")
            connect.assert_called_once()

    @patch("velvet_communications.discovery.time.sleep")
    def test_connection_refused_retry(self, sleep):
        with patch("http.client.HTTPSConnection.connect", side_effect=ConnectionRefusedError()) as connect:
            self.assertEqual(self.registry.reconnect(self.client).state, "offline")
            self.assertEqual(connect.call_count, 2)
