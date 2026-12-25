"""The access token of the gcloud sign-in, for a MongoDB URL with `authMechanism=MONGODB-OIDC`."""

import subprocess

from pymongo.auth_oidc import OIDCCallback, OIDCCallbackContext, OIDCCallbackResult

SIGNED_OUT = "gcloud isn't signed in, run: gcloud auth login"
NOT_INSTALLED = "gcloud isn't installed"


class SignInFailed(Exception):
    """The cloud database could not be signed in to; the text says why."""


class GcloudToken(OIDCCallback):
    def fetch(self, context: OIDCCallbackContext) -> OIDCCallbackResult:
        # `from None` and no text of gcloud in the refusal: its output can carry the token or the account
        try:
            done = subprocess.run(["gcloud", "auth", "print-access-token"], stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=30, check=True)
        except FileNotFoundError:
            raise SignInFailed(NOT_INSTALLED) from None
        except (OSError, subprocess.SubprocessError):
            raise SignInFailed(SIGNED_OUT) from None
        token = done.stdout.decode(errors="replace").strip()
        if not token:
            raise SignInFailed(SIGNED_OUT)
        return OIDCCallbackResult(access_token=token)
