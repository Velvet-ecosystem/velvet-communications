"""Opt-in C4 enrollment with optional scoped bench operations."""
import argparse
import hashlib
import ipaddress
import re
import ssl
import sys
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .founder_snapshot import snapshot
from .handoff import Handoff
from .inference import Inference, loopback_model
from .server_actions import ServerActions
from .device_trust import Credential, DeviceTrust, STATUS


OFFERS = ("storage", "inference", "automation", "media", "jobs", "backup")


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, code, body=b""):
        self.send_response_only(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        server = self.server
        prefix = "/v1/pair/" + server.role + "/"
        scoped = server.role == "home" and self.path.startswith(server.server_prefix)
        if scoped:
            prefix = server.server_prefix
        profile = scoped and self.path == prefix + "profile"
        size = {prefix + "redeem": 64, prefix + "status": 97}.get(self.path)
        if server.drafts is not None:
            size = {prefix + "draft-take": 97, prefix + "draft-release": 130}.get(self.path)
            if size is None:
                return self._reply(400)
        if server.practice is not None:
            if self.path == prefix + "practice-take":
                size = 97
            elif self.path == prefix + "practice-reply":
                length = self.headers.get("Content-Length", "")
                if length not in ("139", "142", "145"):
                    return self._reply(400)
                size = int(length)
            else:
                return self._reply(400)
        reading = self.path == prefix + "snapshot"
        identity = scoped and self.path == prefix + "identity"
        checkin = scoped and self.path == prefix + "check-in" and bool(server.surfaces)
        if checkin or identity or (reading and server.readers) or (profile and server.profile_readers):
            size = 97
        inference = None
        if scoped and server.inference.allowed:
            if self.path == prefix + "prepare-inference":
                inference, size = "prepare-inference", 97
            elif self.path == prefix + "infer":
                length = self.headers.get("Content-Length", "")
                if not re.fullmatch("[0-9]{3,4}", length) or not 135 <= int(length) <= 1411:
                    return self._reply(400)
                inference, size = "infer", int(length)
        operation = None
        if scoped and server.actions.grants:
            name = self.path[len(prefix):]
            if name in ("review-check", "review-retract", "run-check", "run-retract",
                        "review-audit", "run-audit", "latest-audit"):
                operation = name
                size = 130 if name.startswith("run-") else 97
        transfer = None
        memory = scoped and self.path in (prefix + "memory-send", prefix + "memory-take")
        relay = server.memory if memory else server.relay
        route = prefix + "memory-" if memory else prefix
        if scoped and relay.routes:
            if self.path == route + "send":
                length = self.headers.get("Content-Length", "")
                if not re.fullmatch("[0-9]{3,4}", length) or not 175 <= int(length) <= 2891:
                    return self._reply(400)
                transfer, size = "send", int(length)
            elif self.path == route + "take":
                transfer, size = "take", 97
        if (not size or self.requestline.split()[1] != self.path
                or self.headers.get_all("Content-Length") != [str(size)]
                or self.headers.get_all("Content-Type") != ["text/plain"]
                or "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers):
            return self._reply(400)
        raw = self.rfile.read(size)
        if len(raw) != size:
            return self._reply(400)
        if server.drafts is not None:
            return self._reply(*server.drafts.handle(server.registry, self.path[len(prefix):], raw))
        if server.practice is not None:
            return self._reply(*server.practice.handle(server.registry, self.path[len(prefix):], raw))
        if inference:
            return self._reply(*server.inference.handle(server, inference, raw))
        if operation:
            return self._reply(*server.actions.handle(server.registry, server.relay, operation, raw))
        if transfer:
            return self._reply(*relay.handle(server.registry, transfer, raw))
        if size == 64:
            if not re.fullmatch(b"[0-9a-f]{64}", raw):
                return self._reply(400)
            try:
                key = server.registry.redeem(raw.decode("ascii"))
            except PermissionError:
                return self._reply(403)
            return self._reply(200, (key.device_id + "|" + key.token).encode("ascii"))
        if not re.fullmatch(b"[0-9a-f]{32}\\|[0-9a-f]{64}", raw):
            return self._reply(400)
        key = Credential(*raw.decode("ascii").split("|"))
        if checkin:
            if key.device_id not in server.surfaces:
                return self._reply(403)
            try:
                peers = server.registry.active_peers(key)
            except PermissionError:
                return self._reply(403)
            server.expire_surfaces()
            server.seen[key.device_id] = server.clock()
            roles = sorted(server.surfaces[peer] for peer in peers if peer in server.seen)
            offers = server.profile.split(b"|")[2].decode("ascii") if key.device_id in server.profile_readers else "?"
            return self._reply(200, ("aware-v1|" + server.server_id + "|" + offers + "|" +
                                     (",".join(roles) or "-")).encode("ascii"))
        if identity:
            try:
                value = server.registry.identity_for(key)
            except PermissionError:
                return self._reply(403)
            return self._reply(200, ("velvet-v1|" + server.server_id + "|" + value).encode("ascii"))
        ok = server.registry.permits(key, STATUS)
        if profile:
            if not ok or key.device_id not in server.profile_readers:
                return self._reply(403)
            return self._reply(200, server.profile)
        if reading:
            if not ok or key.device_id not in server.readers:
                return self._reply(403)
            try:
                payload = snapshot()
            except Exception:
                # Never send Runtime diagnostics, identifiers or denial details.
                return self._reply(503)
            if not server.registry.permits(key, STATUS):
                return self._reply(403)
            return self._reply(200, payload)
        self._reply(200, b"approved" if ok else b"denied")


class PairingBench(HTTPServer):
    """Serial, time-limited LAN bench. Never attach a public listener."""
    def __init__(self, address, directory, role, cert, key, *, readers=(),
                 profile_readers=(), offers=(), handoffs=(), actions=(), memories=(),
                 surfaces=(), clock=time.monotonic, inference_devices=(), model=None,
                 practice=None, drafts=None):
        if drafts is not None and (role != "founder" or practice is not None):
            raise ValueError("use a dedicated Founder draft listener")
        self.drafts = drafts
        if practice is not None and role != "founder":
            raise ValueError("practice requires Founder")
        self.practice = practice
        self.clock = clock
        self.surfaces = {}
        self.seen = {}
        for entry in surfaces:
            if role != "home" or not re.fullmatch("[0-9a-f]{32}:(android|iphone|founder|home|module|server)", entry):
                raise ValueError("Expected device ID and surface role")
            device, label = entry.split(":")
            if device in self.surfaces or len(self.surfaces) >= 16:
                raise ValueError("Choose up to 16 distinct devices")
            self.surfaces[device] = label
        self.actions = ServerActions(role, actions)
        self.relay = Handoff(handoffs)
        self.memory = Handoff(memories, require_identity=True)
        if role != "home" and (self.relay.routes or self.memory.routes):
            raise ValueError("handoff requires a server registry")
        self.profile_readers = frozenset(profile_readers)
        offers = frozenset(offers)
        self.inference = Inference(role, offers, inference_devices, model, clock)
        if (not offers.issubset(OFFERS) or ((offers or self.profile_readers) and role != "home")
                or any(not re.fullmatch("[0-9a-f]{32}", item) for item in self.profile_readers)):
            raise ValueError("invalid server profile configuration")
        self.readers = frozenset(readers)
        if self.readers and (role != "founder" or any(
                not re.fullmatch("[0-9a-f]{32}", item) for item in self.readers)):
            raise ValueError("expected explicit Founder reader IDs")
        self.role = role
        self.registry = DeviceTrust(directory, role)
        if role == "home":
            self.server_id = self.registry.server_id()
            self.server_prefix = "/v1/pair/server/" + self.server_id + "/"
            advertised = ",".join(item for item in OFFERS if item in offers) or "-"
            self.profile = ("server-v1|" + self.server_id + "|" + advertised).encode("ascii")
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(str(cert), str(key))
        self.recent = deque()
        super().__init__(address, _Handler)

    def expire_surfaces(self):
        now = self.clock()
        for device, stamp in list(self.seen.items()):
            if not 0 <= now - stamp < 30:
                del self.seen[device]

    def service_actions(self):
        if self.drafts is not None:
            self.drafts.poll()
        if self.practice is not None:
            self.practice.check_access(self.registry)
        self.expire_surfaces()
        self.inference.expire()
        self.actions.expire()
        self.actions.tick(self.registry)
        self.relay.expire()
        self.memory.expire()

    def server_close(self):
        if self.drafts is not None:
            self.drafts.cancel()
        if self.practice is not None:
            self.practice.cancel()
        self.seen.clear()
        self.inference.pending.clear()
        self.actions.pending.clear()
        self.actions.queue.clear()
        self.relay.pending.clear()
        self.memory.pending.clear()
        super().server_close()

    def get_request(self):
        sock, peer = super().get_request()
        sock.settimeout(4)
        now = time.monotonic()
        while self.recent and now - self.recent[0] >= 60:
            self.recent.popleft()
        if len(self.recent) >= 30:
            sock.close()
            raise OSError("bench busy")
        self.recent.append(now)
        try:
            return self.context.wrap_socket(sock, server_side=True), peer
        except Exception:
            sock.close()
            raise

    def handle_error(self, request, client_address):
        print("Pairing request failed", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["founder", "home"])
    parser.add_argument("directory", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("invite", "list", "approve", "revoke", "actions", "bind-identity"):
        commands.add_parser(action)
    serve = commands.add_parser("serve")
    serve.add_argument("address")
    serve.add_argument("certificate", type=Path)
    serve.add_argument("private_key", type=Path)
    serve.add_argument("--port", type=int, default=8744)
    serve.add_argument("--reader", action="append", default=[],
                       help="opt in one approved Founder device ID to read host summaries")
    serve.add_argument("--surface", action="append", default=[],
                       help="enable explicit presence for deviceID:android|iphone|founder|home|module|server")
    serve.add_argument("--profile-reader", action="append", default=[],
                       help="allow this approved server device to inspect the profile")
    serve.add_argument("--offer", choices=OFFERS, action="append", default=[],
                       help="declare a service category, without granting access")
    serve.add_argument("--memory-route", action="append", default=[],
                       help="allow one same-identity memory direction, sender:recipient")
    serve.add_argument("--handoff", action="append", default=[],
                       help="allow one direction between approved IDs, sender:recipient")
    serve.add_argument("--allow-action", action="append", default=[],
                       help="explicit device ID followed by :check, :retract or :audit")
    serve.add_argument("--inference-device", action="append", default=[], help="bound device ID allowed to ask one question")
    serve.add_argument("--local-model", help="owner-managed chat model ID")
    serve.add_argument("--model-port", type=int, default=8080, help="loopback chat service port")
    serve.add_argument("--announce", action="store_true",
                       help="advertise a temporary role and code on the selected LAN")
    args = parser.parse_args()
    if args.action == "serve":
        ip = ipaddress.IPv4Address(args.address)
        if not any(ip in ipaddress.ip_network(net) for net in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            parser.error("bind to an explicit private IPv4 address")
        if args.private_key.stat().st_mode & 0o077:
            parser.error("private key must be owner-only")
        with PairingBench((str(ip), args.port), args.directory, args.role,
                          args.certificate, args.private_key, readers=args.reader,
                          profile_readers=args.profile_reader, offers=args.offer,
                          handoffs=args.handoff, actions=args.allow_action, memories=args.memory_route,
                          surfaces=args.surface, inference_devices=args.inference_device,
                          model=loopback_model(args.local_model, args.model_port) if args.local_model else None) as server:
            if args.role == "home":
                print("Server ID", server.server_id)
            pem = args.certificate.read_text().split("-----END CERTIFICATE-----")[0]
            leaf = ssl.PEM_cert_to_DER_cert(pem + "-----END CERTIFICATE-----")
            print(args.role, "https://%s:%d" % server.server_address,
                  hashlib.sha256(leaf).hexdigest(), flush=True)
            if args.announce:
                from .discovery import announce
                role = "server" if args.role == "home" else "founder"
                with announce(str(ip), server.server_port, role) as hint:
                    print("Local discovery label", hint.label, flush=True)
                    server.serve_forever()
            else:
                server.serve_forever()
        return
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("owner console required")
    registry = DeviceTrust(args.directory, args.role)
    if args.role == "home":
        print("Server ID", registry.server_id())
    if args.action == "actions":
        for at, event, device in registry.receipts():
            if event.startswith("action-"):
                print(at, event, device)
        return
    if args.action == "invite":
        print("Private invitation (120 seconds)", registry.invite())
        return
    for device, state in registry.devices():
        print(device, state)
    if args.action != "list":
        device = input("Compare both screens. Enter full device ID to " + args.action + ": ")
        if not re.fullmatch("[0-9a-f]{32}", device):
            parser.error("invalid ID")
        if args.action == "bind-identity":
            if args.role != "home":
                parser.error("Use a server registry")
            import secrets
            value = input("Existing Velvet ID or NEW to generate one > ")
            if value == "NEW":
                value = secrets.token_hex(16)
            if not re.fullmatch("[0-9a-f]{32}", value):
                parser.error("invalid Velvet ID")
            print("Velvet ID", value)
            print("Enables same-identity handoffs only, including after restart.")
            if input("Type BIND to confirm > ") != "BIND":
                return
            registry.bind_identity(device, value)
        elif args.action == "approve":
            registry.approve_status(device)
        else:
            registry.revoke(device)
        print("Updated", args.role)


if __name__ == "__main__":
    main()
