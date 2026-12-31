#!/usr/bin/env python3
"""Plays Google's sign-in proxy in front of a local demo MoneyFlow. Test use only."""
import argparse
import http.client
import http.server
import json
import math
import socketserver
import threading
import time
import urllib.parse

TOKEN = "Bearer stub-token"
SKIP = ("connection", "content-length", "transfer-encoding", "keep-alive")

state = {"fail": 0, "once": False, "path": "", "delay": 0.0}
lock = threading.Lock()


def parse(name, value):
    if name == "fail" and value in ("0", "401", "403", "500"):
        return int(value)
    if name == "once" and value in ("0", "1"):
        return value == "1"
    if name == "path" and (not value or value.startswith("/")):
        return value
    if name == "delay":
        number = float(value)
        if math.isfinite(number) and number >= 0:
            return number
    raise ValueError(name)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, status, body, headers=(("Content-Type", "application/json"),)):
        try:
            self.send_response_only(status)
            for name, value in headers:
                if name.lower() not in SKIP:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the app gave up waiting

    def control(self, query):
        try:
            pairs = urllib.parse.parse_qsl(query, keep_blank_values=True, strict_parsing=bool(query))
            changes = {name: parse(name, value) for name, value in pairs}
        except ValueError:
            return self.answer(400, b'{"detail":"bad switch"}')
        with lock:
            state.update(changes)
            body = json.dumps(state).encode()
        self.answer(200, body)

    def forced(self, path):
        with lock:
            status = state["fail"] if path.startswith(state["path"]) else 0
            if status and state["once"]:
                state.update(fail=0, once=False)
            return status

    def forward(self, body):
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "authorization")}
        upstream = http.client.HTTPConnection("127.0.0.1", self.server.to, timeout=60)
        try:
            upstream.request(self.command, self.path, body=body or None, headers=headers)
            r = upstream.getresponse()
            return r.status, r.read(), r.getheaders()
        except (OSError, http.client.HTTPException):
            return 502, b'{"detail":"upstream down"}', (("Content-Type", "application/json"),)
        finally:
            upstream.close()

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/__stub":
            return self.control(url.query)
        header = self.headers.get("Authorization", "")
        scheme, _, value = header.partition(" ")
        token = header == TOKEN or (self.server.any_token and scheme == "Bearer" and bool(value.strip()))
        status = self.forced(url.path) or (0 if token else 401)
        if status:
            result = status, b'{"detail":"stub"}'
        else:
            time.sleep(state["delay"])
            result = self.forward(body)
        # Logged before the answer, so the line is there once the client has it.
        self.write_log(result[0], token, len(body))
        self.answer(*result)

    def write_log(self, status, token, length):
        if not self.server.log:
            return
        line = {"method": self.command, "path": self.path, "status": status, "token": token,
                "origin": "Origin" in self.headers, "length": length}
        with lock, open(self.server.log, "a") as f:
            f.write(json.dumps(line) + "\n")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = handle_any


class Server(http.server.ThreadingHTTPServer):
    any_token = False

    def server_bind(self):
        # HTTPServer also looks up the host's name, which can take over 30 s on GitHub's Macs.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--port", type=int, default=8872)
    args.add_argument("--to", type=int, default=8871)
    args.add_argument("--delay", default="0")
    args.add_argument("--fail", default="0")
    args.add_argument("--once", action="store_true")
    args.add_argument("--path", default="")
    args.add_argument("--log")
    args.add_argument("--any-token", action="store_true", help="accept any token, for one real sign-in by hand")
    opts = args.parse_args()
    try:
        for name, value in (("delay", opts.delay), ("fail", opts.fail), ("path", opts.path)):
            state[name] = parse(name, value)
    except ValueError as e:
        args.error(f"bad --{e}")
    state["once"] = opts.once
    server = Server(("127.0.0.1", opts.port), Handler)
    server.to, server.log, server.any_token = opts.to, opts.log, opts.any_token
    print(f"listening on 127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
