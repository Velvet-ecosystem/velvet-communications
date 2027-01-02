import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from velvet_communications.discovery import SERVICE, Hint, Registry, _Listener, announce, browse
from velvet_communications.sdk import Client, Endpoint, ProtocolError, Refused


class DiscoveryTests(unittest.TestCase):
    def test_bounded_and_isolated(self):
        listener = _Listener()
        suffix = "." + SERVICE
        for label in ("v1-owner-012345abcdef", "v1-server-abc", "v1-server-012345abcdef\n",
                      "v1-server-012345abcdef.local.", "v1-server-012345abcdeG", "v2-module-012345abcdef"):
            listener.add_service(None, SERVICE, label + suffix)
        listener.add_service(None, "_http._tcp.local.", "v1-server-012345abcdef" + suffix)
        self.assertEqual(listener.snapshot(), ())
        for i in range(100):
            name = f"v1-server-{i:012x}" + suffix
            listener.add_service(None, SERVICE, name)
            listener.update_service(None, SERVICE, name)
        self.assertEqual(len(listener.snapshot()), 32)
        listener.remove_service(None, SERVICE, "v1-server-000000000000" + suffix)
        self.assertEqual(len(listener.snapshot()), 31)
        self.assertRaises(TypeError, Registry().refresh, listener.snapshot()[0])

    def test_disallowed_interfaces_and_time(self):
        for address in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "192.168.0.256", "example.org"):
            self.assertRaises(ValueError, browse, address)
        for seconds in (0, 11, True, 1.5):
            self.assertRaises(ValueError, browse, "10.1.0.4", seconds)

    def test_simulated_advertiser_and_browser(self):
        zc = Mock()
        browser = Mock()
        announced = []

        def info(kind, name, **kwargs):
            announced.append((kind, name, kwargs))
            return "record"

        def listen(instance, kind, listener):
            for service, name, _ in announced:
                listener.add_service(instance, service, name)
            return browser

        module = SimpleNamespace(IPVersion=SimpleNamespace(V4Only=4), Zeroconf=Mock(return_value=zc),
                                 ServiceInfo=info, ServiceBrowser=listen)
        with patch.dict(sys.modules, {"zeroconf": module}), patch("time.sleep"), patch.object(
                Endpoint, "_post", side_effect=AssertionError("must not contact peers")):
            with announce("192.168.1.2", 8744, "server") as first:
                with announce("192.168.1.3", 8745, "module") as second:
                    self.assertEqual(set(browse("192.168.1.4")), {first, second})
            with self.assertRaises(RuntimeError):
                with announce("192.168.1.2", 8744, "server") as fresh:
                    self.assertNotEqual(first.code, fresh.code)
                    raise RuntimeError("stop")
            self.assertEqual(zc.unregister_service.call_count, 3)
            self.assertEqual(zc.close.call_count, 4)
            browser.cancel.assert_called_once()
            self.assertEqual(announced[0][2]["properties"], {})
            self.assertEqual(announced[0][2]["server"], first.label + ".local.")
            self.assertNotIn("192.168", first.label)

    def test_registry_expiry_and_denial(self):
        now = [100]
        registry = Registry(clock=lambda: now[0])
        endpoint = Endpoint("10.0.0.2", 8744, "a"*64, "server", "b"*32)
        client = Client(endpoint, "c"*32, "d"*64)
        key = endpoint, client.device_id
        profile = "server-v1|" + endpoint.server_id + "|storage,jobs"
        with patch.object(Endpoint, "_post", side_effect=[
                "approved", profile, "approved", profile, "denied",
                "approved", Refused(403), ProtocolError("offline")]) as call:
            self.assertEqual(registry.refresh(client, include_profile=True).offers, ("storage", "jobs"))
            self.assertNotIn(client.token, repr(registry.records()))
            now[0] += 30
            self.assertEqual(registry.records()[key].state, "stale")
            self.assertFalse(registry.records()[key].offers)
            registry.refresh(client, include_profile=True)
            self.assertEqual(registry.refresh(client, include_profile=True).state, "denied")
            self.assertFalse(registry.records()[key].offers)
            self.assertEqual(call.call_count, 5)
            self.assertEqual(registry.refresh(client, include_profile=True).state, "refused")
            self.assertEqual(registry.refresh(client).state, "unverified")
            registry.forget(client)
            self.assertEqual(registry.records(), {})

    def test_registry_does_not_cross_enrollments(self):
        registry = Registry()
        with patch.object(Endpoint, "_post", return_value="approved"):
            for i in range(33):
                endpoint = Endpoint("10.0.0.2", 8744, "a"*64, "server", "b"*32)
                registry.refresh(Client(endpoint, f"{i:032x}", "c"*64))
            self.assertEqual(len(registry.records()), 32)
            self.assertNotIn((endpoint, "0"*32), registry.records())

    def test_local_default_and_no_implicit_contact(self):
        registry = Registry()
        with patch.object(Endpoint, "_post", side_effect=AssertionError("unexpected network")):
            self.assertEqual(registry.plan("jobs", local_available=True).state, "local")
            self.assertEqual(registry.plan("jobs", local_available=False).state, "unavailable")
            self.assertRaises(ValueError, registry.plan, "actuate", local_available=True)
            self.assertRaises(ValueError, registry.plan, "jobs", local_available=1)
            self.assertRaises(TypeError, registry.plan, "media", local_available=False,
                              candidates=[Hint("server", "a"*12)])

    def test_scoped_routing_expiry_and_ties(self):
        from dataclasses import replace
        now = [1]
        registry = Registry(clock=lambda: now[0])
        first = Client(Endpoint("10.0.0.2", 8744, "a"*64, "server", "b"*32), "c"*32, "d"*64)
        second = replace(first, endpoint=replace(first.endpoint, pin="e"*64, server_id="f"*32))
        def plan(*clients):
            return registry.plan("media", local_available=False, candidates=clients)
        with patch.object(Client, "approved", return_value=True), patch.object(
                Client, "profile", return_value=("media",)):
            for app in (first, second):
                registry.refresh(app, include_profile=True)
        self.assertEqual(plan().state, "unavailable")
        self.assertEqual(plan(replace(first, device_id="1"*32)).state, "unavailable")
        self.assertEqual(plan(first, first).state, "review")
        both = plan(first, second)
        self.assertEqual(both.state, "choose")
        self.assertNotIn(first.token, repr(both))
        self.assertRaises(ValueError, registry.review, plan(first), second)
        with patch.object(Endpoint, "_post", side_effect=OSError()) as post:
            self.assertEqual(registry.review(both, first).state, "unavailable")
            post.assert_called_once()
            self.assertEqual(plan(second).state, "review")
            now[0] += 30
            self.assertEqual(registry.review(both, second).state, "unavailable")
            post.assert_called_once()
        registry.offline()
        self.assertFalse(plan(first, second).candidates)
