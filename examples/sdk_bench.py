"""Run a disposable example on loopback. Never point this demo at real devices."""
import hashlib
import ssl
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

from velvet_communications.pairing_host import PairingBench
from velvet_communications.sdk import Endpoint


@contextmanager
def serve(folder, cert, key, **config):
    with PairingBench(("127.0.0.1", 0), folder, "home", cert, key, **config) as host:
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
        endpoint = Endpoint("127.0.0.1", host.server_port, pin, "server", host.server_id, str(cert))
        worker = Thread(target=host.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield host.registry, endpoint
        finally:
            host.shutdown()
            worker.join()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        cert, key = folder / "cert.pem", folder / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=localhost", "-addext",
                        "subjectAltName=IP:127.0.0.1", "-out", str(cert), "-keyout",
                        str(key)], check=True, stderr=subprocess.DEVNULL)
        # Only the throwaway example combines local owner and client operations.
        with serve(folder, cert, key) as (owner, endpoint):
            trial = endpoint.enroll(owner.invite())
            if trial.approved():
                raise RuntimeError("Expected pending approval")
            print("Enrollment pending")
            owner.approve_status(trial.device_id)
            if not trial.approved():
                raise RuntimeError("Expected approval")
            print("Owner approved the test application")
            owner.revoke(trial.device_id)
            if trial.approved():
                raise RuntimeError("Expected revocation")
            print("Revocation confirmed")


if __name__ == "__main__":
    main()
