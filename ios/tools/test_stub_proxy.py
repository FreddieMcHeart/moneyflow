import http.client
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from stub_proxy import Server

PROXY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stub_proxy.py")
AUTH = {"Authorization": "Bearer stub-token"}


class Echo(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        out = json.dumps({"method": self.command, "path": self.path, "body": body.decode(),
                          "auth": self.headers.get("Authorization")}).encode()
        self.send_response(201 if self.path == "/created" else 200)
        self.send_header("Set-Cookie", "a=1")
        self.send_header("Set-Cookie", "b=2")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, r.headers, r.read()
    finally:
        c.close()


class StubProxyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.echo = Server(("127.0.0.1", 0), Echo)
        threading.Thread(target=cls.echo.serve_forever, args=(0.05,), daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.echo.shutdown()
        cls.echo.server_close()

    def start(self, *args, to=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = os.path.join(tmp.name, "log")
        # --port 0: the proxy prints the port it got
        p = subprocess.Popen(
            [sys.executable, PROXY, "--port", "0", "--to", str(to or self.echo.server_port),
             "--log", self.log, *args],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.wait)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.kill)
        line = p.stdout.readline()
        self.assertTrue(line.startswith("listening on 127.0.0.1:"), line)
        self.port = int(line.rsplit(":", 1)[1])

    def status(self, path="/api/x", headers=AUTH, method="GET"):
        return request(self.port, method, path, headers)[0]

    def switch(self, query=""):
        status, _, body = request(self.port, "GET", "/__stub" + ("?" + query if query else ""))
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_no_token(self):
        self.start()
        self.assertEqual(self.status(headers={}), 401)

    def test_wrong_token(self):
        self.start()
        for value in ("Bearer probe-token", "stub-token", "Bearer stub-token2"):
            self.assertEqual(self.status(headers={"Authorization": value}), 401, value)

    def test_any_token(self):
        self.start("--any-token")
        self.assertEqual(self.status(headers={"Authorization": "Bearer made-up-secret"}), 200)
        for value in ("made-up-secret", "Bearer ", "Bearer", "Basic made-up"):
            self.assertEqual(self.status(headers={"Authorization": value}), 401, value)
        self.assertEqual(self.status(headers={}), 401)
        with open(self.log) as f:
            text = f.read()
        self.assertNotIn("made-up-secret", text)
        self.assertIs(json.loads(text.splitlines()[0])["token"], True)

    def test_passes_request_and_answer(self):
        self.start()
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            sent = "" if method == "GET" else "made up " + method
            status, _, body = request(self.port, method, "/api/x?q=1&r=%D0%B0", AUTH, sent or None)
            self.assertEqual(status, 200, method)
            self.assertEqual(json.loads(body), {"method": method, "path": "/api/x?q=1&r=%D0%B0",
                                                "body": sent, "auth": None})
        self.assertEqual(self.status("/created"), 201)

    def test_repeated_answer_headers(self):
        self.start()
        headers = request(self.port, "GET", "/", AUTH)[1]
        self.assertEqual(headers.get_all("Set-Cookie"), ["a=1", "b=2"])
        for name in ("Content-Length", "Date", "Server"):
            self.assertEqual(len(headers.get_all(name)), 1, name)

    def test_fail_switch(self):
        for code in (401, 403, 500):
            self.start("--fail", str(code))
            self.assertEqual([self.status("/"), self.status(), self.status()], [code] * 3)

    def test_once(self):
        self.start("--fail", "500", "--once")
        self.assertEqual([self.status(), self.status()], [500, 200])
        self.assertEqual(self.switch(), {"fail": 0, "once": False, "path": "", "delay": 0.0})

    def test_path(self):
        self.start("--fail", "403", "--once", "--path", "/api")
        self.assertEqual([self.status("/page"), self.status(), self.status()], [200, 403, 200])

    def test_delay(self):
        self.start("--delay", "0.3")
        began = time.monotonic()
        self.assertEqual(self.status(), 200)
        self.assertGreaterEqual(time.monotonic() - began, 0.3)

    def test_switch_at_run_time(self):
        self.start()
        on = {"fail": 401, "once": True, "path": "/api", "delay": 0.1}
        self.assertEqual(self.switch("fail=401&once=1&path=/api&delay=0.1"), on)
        self.assertEqual(self.switch(), on)
        self.assertEqual([self.status("/page"), self.status(), self.status()], [200, 401, 200])
        self.switch("fail=500&once=0&path=&delay=0")
        self.assertEqual([self.status("/page"), self.status()], [500, 500])
        self.assertEqual(self.switch("fail=0")["fail"], 0)
        self.assertEqual(self.status(), 200)

    def test_bad_switch(self):
        self.start("--fail", "403")
        before = self.switch()
        for query in ("nope=1", "fail=418", "fail=x", "fail=", "once=2", "delay=-1", "delay=nan",
                      "delay=inf", "delay=x", "path=api", "fail=500&nope=1", "once=1&delay=x"):
            self.assertEqual(request(self.port, "GET", "/__stub?" + query)[0], 400, query)
            self.assertEqual(self.switch(), before, query)

    def test_upstream_down(self):
        self.start(to=free_port())
        self.assertEqual(self.status(), 502)

    def test_log(self):
        self.start()
        request(self.port, "POST", "/api/x?q=1", {**AUTH, "Origin": "moneyflow://app"}, "made-up-body")
        self.status(headers={"Authorization": "Bearer wrong-secret"})
        self.status(headers={})
        with open(self.log) as f:
            text = f.read()
        for secret in ("stub-token", "wrong-secret", "made-up-body"):
            self.assertNotIn(secret, text)
        self.assertEqual([json.loads(line) for line in text.splitlines()], [
            {"method": "POST", "path": "/api/x?q=1", "status": 200, "token": True, "origin": True, "length": 12},
            {"method": "GET", "path": "/api/x", "status": 401, "token": False, "origin": False, "length": 0},
            {"method": "GET", "path": "/api/x", "status": 401, "token": False, "origin": False, "length": 0},
        ])


if __name__ == "__main__":
    unittest.main()
