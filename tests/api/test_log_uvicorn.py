"""A real uvicorn on a free port: nothing it writes holds the address of a request (MF-53/T4). Made-up data only."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from moneyflow.storage.store import is_cloud
from tests.services.test_screens import seed

WORD = "zebraquill"
SRC = Path(__file__).parents[2] / "src"
# `serve` in local mode refuses a cloud database (tests/test_cloud_refusal.py); here only the output matters.
NO_REFUSAL = ("import sys; from moneyflow.storage import store; store.is_cloud = lambda url: False; "
              "from moneyflow.__main__ import main; sys.exit(main())")


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_for(port, process):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.1)
    raise AssertionError("the server did not start")


def test_the_output_of_the_server_does_not_hold_the_address(mongo_db_url, mongo_conn):
    seed(mongo_conn)
    port = _free_port()
    env = {name: value for name, value in os.environ.items() if name not in ("K_SERVICE", "CLOUD_RUN_JOB")}
    env.update(MONEYFLOW_AUTH="local", PYTHONPATH=str(SRC))
    env.pop("PYTHONUNBUFFERED", None)  # a line has to be flushed by the app itself
    start = ["-c", NO_REFUSAL] if is_cloud(mongo_db_url) else ["-m", "moneyflow"]
    process = subprocess.Popen(
        [sys.executable, *start, "serve", "--db", mongo_db_url, "--port", str(port)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        _wait_for(port, process)
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/transactions?text={WORD}&category={WORD}",
            headers={"referer": f"http://127.0.0.1/?q={WORD}"})
        with urllib.request.urlopen(request, timeout=10) as answer:
            assert answer.status == 200
    finally:
        process.terminate()
        try:
            output, _ = process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
    assert WORD not in output
    found = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    assert [(line["route"], line["status"]) for line in found] == [("/api/transactions", 200)], output
