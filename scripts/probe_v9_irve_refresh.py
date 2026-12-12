#!/usr/bin/env python3
"""Bounded same-URL IRVE refresh trial; never deploys or calls the supplier."""
import hashlib
import json
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from stage_v9_collection import FR, download, latest_candidates, materialize, utc

SEED_ARTIFACT = 16171955806  # Approved 8 December generation, never a production fallback.
INTERVAL = 300
COUNT = 2


def verify_body(body, expected):
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError("IRVE response does not match the admitted extraction")


def main():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)

        def prepare(artifact):
            folder = root / str(artifact["id"])
            receipt = materialize(download(artifact["id"]), FR, artifact, folder)
            body = (folder / "data/national/france-irve-static-v9/all.json.gz").read_bytes()
            verify_body(body, receipt["allSha256"])
            return receipt, body

        seed = next((a for a in latest_candidates(FR) if a["id"] == SEED_ARTIFACT), None)
        if seed is None:
            raise RuntimeError("The exact replay seed is no longer available")
        active = prepare(seed)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                receipt, body = active
                if self.path not in ("/irve/all.json.gz", "/irve/receipt.json"):
                    self.send_error(404)
                    return
                is_data = self.path.endswith(".gz")
                response = body if is_data else json.dumps(receipt).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(response)))
                self.send_header("Content-Type", "application/gzip" if is_data else "application/json")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(response)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/irve/"

        def verify_served():
            with urlopen(url + "receipt.json", timeout=10) as response:
                receipt = json.load(response)
            with urlopen(url + "all.json.gz", timeout=30) as response:
                verify_body(response.read(), receipt["allSha256"])
            if receipt != active[0]:
                raise ValueError("Same URL returned an unexpected generation")
            return receipt

        try:
            before = verify_served()
            print(json.dumps({"phase": "before", "artifactId": before["artifactId"],
                              "sourceRetrievedAt": before["sourceRetrievedAt"]}), flush=True)
            next_poll = time.monotonic() + INTERVAL
            changes = 0
            for poll in range(1, COUNT + 1):
                time.sleep(max(0, next_poll - time.monotonic()))
                next_poll += INTERVAL
                latest = next(latest_candidates(FR))
                updated = False
                # Download and validate before switching the pointer. Subsequent
                # polls do not redownload an unchanged artifact.
                if (latest["id"] != active[0]["artifactId"]
                        and latest["digest"] != "sha256:" + active[0]["archiveSha256"]):
                    proposed = prepare(latest)
                    if utc(proposed[0]["sourceRetrievedAt"]) < utc(active[0]["sourceRetrievedAt"]):
                        raise ValueError("Rejected an IRVE rollback")
                    active = proposed
                    changes += 1
                    updated = True
                after = verify_served()
                print(json.dumps({"phase": "poll", "poll": poll, "changed": updated,
                                  "artifactId": after["artifactId"], "sourceRetrievedAt": after["sourceRetrievedAt"],
                                  "allSha256": after["allSha256"], "sameAddress": True}), flush=True)
            if changes == 0:
                raise RuntimeError("Trial did not observe a change from the replay seed")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
