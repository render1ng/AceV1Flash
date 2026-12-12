"""The Rust loopback proxy against the reference recorded from the original Python proxy (see http_parity)."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
import unittest

from http_parity import BINARY, ServicePair, port


class Upstream(BaseHTTPRequestHandler):
    def respond(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        payload = json.dumps(
            {
                "method": self.command,
                "path": self.path,
                "body": body,
                "content_type": self.headers.get("Content-Type"),
            }
        ).encode()
        self.send_response(503 if "fail" in self.path else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = respond
    do_POST = respond

    def log_message(self, *_):
        pass


class ProxyParity(ServicePair):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ports = [port(), port()]
        self.processes, self.logs = [], []
        self.identifiers = [{}, {}]
        self.start_reference()
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        Thread(target=self.upstream.serve_forever, daemon=True).start()
        self.addCleanup(self.upstream.server_close)
        self.addCleanup(self.upstream.shutdown)
        self.addCleanup(self.close)
        for index in range(2):
            command = [str(BINARY), "serve"]
            command += [
                "--port",
                str(self.ports[index]),
                "--upstream-port",
                str(self.upstream.server_port),
            ]
            log = (self.root / f"{index}.log").open("wb")
            self.logs.append(log)
            self.processes.append(subprocess.Popen(command, stdout=log, stderr=log))
        self.wait(lambda: all(self.request(index, "/")[0] == 200 for index in range(2)))

    def test_static_assets_and_forwarded_methods_body_and_status(self):
        for path in (
            "/",
            "/app.js",
            "/api/info",
            "/api/sessions?fail=1",
            "/api/sessions/" + "a" * 32 + "/events?since=3",
        ):
            self.paired(path)
        self.paired("/api/sessions", {"caption": "test"})
        self.paired("/api/sessions/" + "a" * 32 + "/pause", {})

    def test_only_original_tunnel_routes_are_forwarded(self):
        for path in (
            "/api/library",
            "/api/prompts",
            "/api/settings",
            "/unknown",
            "/api/sessions/" + "a" * 32 + "/unknown",
        ):
            replies = self.paired(path)
            self.assertEqual(replies[0][0], 404)
        self.paired("/", {})

    def test_unreachable_upstream_error(self):
        self.upstream.shutdown()
        self.upstream.server_close()
        replies = self.paired("/api/info")
        self.assertEqual(replies[0], (502, {"error": "The upstream service is unreachable"}))

    def test_original_request_size_limit(self):
        # The original rejects Content-Length before reading a body; observe the response
        # directly instead of racing an uploader against the server closing its connection.
        replies = []
        for port_number in self.ports:
            connection = HTTPConnection("127.0.0.1", port_number, timeout=3)
            try:
                connection.putrequest("POST", "/api/sessions")
                connection.putheader("Content-Length", "2000001")
                connection.endheaders()
                response = connection.getresponse()
                replies.append((response.status, response.read()))
            finally:
                connection.close()
        self.assertEqual(replies[0], replies[1])
        self.assertEqual(replies[0][0], 413)


if __name__ == "__main__":
    unittest.main(verbosity=2)
