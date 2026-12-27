"""Starting the bank job in Cloud Run."""

import http.client
import json
import urllib.error
import urllib.request

_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
_TIMEOUT = 10  # seconds, for each of the two requests


class NotStarted(Exception):
    """Google didn't start the job; `status` is the HTTP status, if there was one."""

    def __init__(self, status: int | None = None) -> None:
        super().__init__("Google did not start the job")
        self.status = status


class NoAnswer(Exception):
    """Google was asked to start the job and said nothing, so the job may be on its way."""

    def __init__(self) -> None:
        super().__init__("Google did not answer")


def _send(url: str, headers: dict[str, str], data: bytes | None = None) -> bytes:
    """A GET, or a POST when there is `data`; the body of the answer."""
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer:
        return answer.read()


def _token() -> str:
    """The app's own access token, from the machine it runs on."""
    try:
        token = json.loads(_send(_TOKEN_URL, {"Metadata-Flavor": "Google"}))["access_token"]
    except urllib.error.HTTPError as error:  # before OSError, which it also is
        raise NotStarted(error.code) from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise NotStarted from None
    if not token:
        raise NotStarted
    return token


def run_job(job: str) -> None:
    """Ask Google to run `job`, its full name; NotStarted or NoAnswer."""
    headers = {"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"}
    try:
        _send(f"https://run.googleapis.com/v2/{job}:run", headers, b"")
    except urllib.error.HTTPError as error:
        raise NotStarted(error.code) from None
    except (OSError, http.client.HTTPException):
        raise NoAnswer from None
