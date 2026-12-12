"""Local service traffic bypasses shell proxies; remote traffic retains them.

Uses a no-model executor and a proxy that resets every connection.
ACEMUSIC_TEST_BINARY may select an isolated build instead of target/debug.
"""

import json
import os
from pathlib import Path
import socket
import socketserver
import struct
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import service as lifecycle

BINARY = Path(os.environ.get("ACEMUSIC_TEST_BINARY", lifecycle.BINARY))
lifecycle.BINARY = BINARY


class ResetProxy(socketserver.BaseRequestHandler):
    def handle(self):
        self.server.hits += 1
        # Reproduce the observed proxy failure without using a real proxy service.
        self.request.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))


class ReadyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        payload = json.dumps({"readiness": "ready"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class LoopbackProxy(unittest.TestCase):
    def setUp(self):
        self.proxy = socketserver.ThreadingTCPServer(("127.0.0.1", 0), ResetProxy)
        self.proxy.hits = 0
        self.proxy.daemon_threads = True
        thread = threading.Thread(target=self.proxy.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.proxy.server_close)
        self.addCleanup(self.proxy.shutdown)

    def proxy_env(self, env):
        env = dict(env)
        for name in ("NO_PROXY", "no_proxy"):
            env.pop(name, None)
        proxy = f"http://127.0.0.1:{self.proxy.server_address[1]}"
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env[name] = proxy
        return env

    def invoke(self, env, *arguments):
        return subprocess.run([str(BINARY), *arguments], env=env, capture_output=True, text=True, timeout=15)

    def test_loopback_start_stop_without_no_proxy(self):
        for hostname in ("127.0.0.1", "localhost"):
            with self.subTest(hostname=hostname):
                fixture = lifecycle.NativeService("runTest")
                try:
                    fixture.setUp()
                    # Matches the user's sequence: foreground serve, Ctrl-C,
                    # service stop, then service start. No real models are loaded.
                    fixture.process.send_signal(lifecycle.signal.SIGINT)
                    self.assertEqual(fixture.process.wait(timeout=10), 0)
                    env = self.proxy_env(fixture.client_env())
                    env["ACEMUSIC_HOST"] = f"http://{hostname}:{fixture.port}"
                    arguments = ["service", "start", "--out", str(fixture.root / "audio"), "--json"]
                    # Ensure assertion failures cannot leave the detached test service running.
                    fixture.addCleanup(lambda: fixture.cli("service", "stop", "--quiet"))
                    for command in [
                        ["service", "stop", "--json"],
                        arguments,
                        arguments,
                        ["ps", "--json"],
                        ["service", "stop", "--json"],
                        ["service", "stop", "--json"],
                    ]:
                        result = self.invoke(env, *command)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        reply = json.loads(result.stdout)
                        if command[:2] == ["service", "start"]:
                            self.assertEqual(reply["readiness"], "ready")
                        elif command[:2] == ["service", "stop"]:
                            self.assertFalse(reply["running"])
                    self.assertEqual(self.proxy.hits, 0)
                finally:
                    fixture.doCleanups()

    def test_ipv6_loopback_bypasses_proxy(self):
        class IPv6Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        try:
            server = IPv6Server(("::1", 0), ReadyHandler)
        except OSError as error:
            self.skipTest(f"IPv6 loopback unavailable: {error}")
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        env = self.proxy_env(os.environ)
        env["ACEMUSIC_HOST"] = f"http://[::1]:{server.server_port}"
        result = self.invoke(env, "service", "start", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["readiness"], "ready")
        self.assertEqual(self.proxy.hits, 0)

    def test_explicit_port_overrides_remote_proxy_policy(self):
        fixture = lifecycle.NativeService("runTest")
        try:
            fixture.setUp()
            env = self.proxy_env(fixture.client_env())
            env["ACEMUSIC_HOST"] = "http://acemusic.invalid:8765"
            result = self.invoke(env, "service", "start", "--port", str(fixture.port), "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["host"], f"http://127.0.0.1:{fixture.port}")
            self.assertEqual(self.proxy.hits, 0)
        finally:
            fixture.doCleanups()

    def test_remote_service_keeps_proxy(self):
        env = self.proxy_env(os.environ)
        env["ACEMUSIC_HOST"] = "http://acemusic.invalid:8765"
        result = self.invoke(env, "service", "stop", "--json")
        self.assertNotEqual(result.returncode, 0)
        self.assertGreater(self.proxy.hits, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
