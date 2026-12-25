"""The encrypted copy of the store in one file.

The file is `MFCOPY1`, a JSON line with the settings of scrypt, the salt and the nonce, then the AES-256-GCM
ciphertext; the two lines are its additional data. Inside are lines of canonical Extended JSON: the first one
describes the copy, then one per document.
"""

import base64
import json
import os
import tempfile
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from bson import json_util
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from moneyflow.storage import marks, store, whole

_MAGIC = b"MFCOPY1\n"
_FORMAT = 1
_SCRYPT = {"n": 2**17, "r": 8, "p": 1}
_TEXT = json_util.CANONICAL_JSON_OPTIONS.with_options(tz_aware=False, tzinfo=None)


class CopyRefused(Exception):
    """The copy is not saved or not loaded; the text says why."""


def _text(value: dict) -> str:
    return json_util.dumps(value, json_options=_TEXT)


def _key(passphrase: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, **_SCRYPT).derive(passphrase.encode())


def _seal(lines: list[str], passphrase: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(12)
    header = _SCRYPT | {"salt": base64.b64encode(salt).decode(), "nonce": base64.b64encode(nonce).decode()}
    head = _MAGIC + json.dumps(header).encode() + b"\n"
    body = "".join(line + "\n" for line in lines).encode()
    return head + AESGCM(_key(passphrase, salt)).encrypt(nonce, body, head)


def _write_new(path: Path, data: bytes) -> None:
    """The whole file under its name with mode 600, or no file at all; a file that is there already stays."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path)  # unlike replace, it fails when the name is taken
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_copy(conn: store.Connection, path: Path, passphrase: str, *, now: datetime) -> dict[str, int]:
    """Write the copy; the count of documents per collection."""
    if path.exists():
        raise CopyRefused(f"the file exists already: {path}")
    if marks.is_loading(conn):
        raise CopyRefused("a load of this store didn't finish, so documents may be missing")
    documents = whole.read_all(conn)
    counts = {name: len(found) for name, found in documents.items()}
    first = {"format": _FORMAT, "app": version("moneyflow"), "at": now.isoformat(), "counts": counts}
    lines = [json.dumps(first)]
    lines += [_text({"c": name, "d": d}) for name, found in documents.items() for d in found]
    _write_new(path, _seal(lines, passphrase))
    return counts


def _header(data: bytes) -> tuple[bytes, bytes, bytes]:
    """(additional data, salt, nonce); other settings of scrypt are refused before a key is made."""
    if not data.startswith(_MAGIC):
        raise CopyRefused("the file is not a copy of the store")
    end = data.index(b"\n", len(_MAGIC)) + 1
    header = json.loads(data[len(_MAGIC):end])
    if {name: header[name] for name in _SCRYPT} != _SCRYPT:
        raise CopyRefused("the file has other settings of scrypt")
    return data[:end], base64.b64decode(header["salt"]), base64.b64decode(header["nonce"])


def _decrypt(data: bytes, passphrase: str) -> list[str]:
    head, salt, nonce = _header(data)
    try:
        body = AESGCM(_key(passphrase, salt)).decrypt(nonce, data[len(head):], head)
    except InvalidTag:
        raise CopyRefused("wrong passphrase, or the file is changed or cut") from None
    return body.decode().removesuffix("\n").split("\n")


def _documents(lines: list[str]) -> dict[str, list[dict]]:
    first = json.loads(lines[0])
    if first["format"] != _FORMAT:
        raise CopyRefused(f"the file has format {first['format']}, this version reads format {_FORMAT}")
    documents: dict[str, list[dict]] = {name: [] for name in store.COLLECTIONS}
    for line in lines[1:]:
        entry = json_util.loads(line, json_options=_TEXT)
        documents[entry["c"]].append(entry["d"])
    if {n: c for n, c in first["counts"].items() if c} != {n: len(d) for n, d in documents.items() if d}:
        raise CopyRefused("the counts of the file don't match its documents")
    return whole.without_marks(documents)


def _open(path: Path, passphrase: str) -> dict[str, list[dict]]:
    """Every document of the file, or CopyRefused. No text of the file goes into an error."""
    data = path.read_bytes()
    try:
        return _documents(_decrypt(data, passphrase))
    except (ValueError, KeyError, TypeError, IndexError):
        raise CopyRefused("the file is not a copy this version can read") from None


def _by_id(documents: list[dict]) -> dict[str, str]:
    return {_text({"_id": d["_id"]}): json_util.dumps(d, json_options=_TEXT, sort_keys=True) for d in documents}


def _differences(wanted: list[dict], found: list[dict]) -> tuple[int, int, int]:
    """(missing, extra, different); the texts are compared, as == takes 1.0 for 1.00 and int64 for int32."""
    file, stored = _by_id(wanted), _by_id(found)
    different = sum(1 for i in file.keys() & stored.keys() if file[i] != stored[i])
    return len(file.keys() - stored.keys()), len(stored.keys() - file.keys()), different


def _compare(conn: store.Connection, documents: dict[str, list[dict]]) -> dict[str, tuple[int, int, int]]:
    stored = whole.read_all(conn)
    return {name: _differences(documents[name], stored[name]) for name in documents}


def _refuse_target(conn: store.Connection) -> None:
    if not whole.has_indexes(conn):
        raise CopyRefused("the store has no indexes, run migrate first")
    if not marks.is_loading(conn) and any(whole.read_all(conn).values()):
        raise CopyRefused("the store has documents, load into an empty one")


def load_copy(conn: store.Connection, path: Path, passphrase: str, *, live: bool, now: datetime) -> dict[str, int]:
    """Load the copy into an empty store; the count of documents per collection.

    The `loading` mark is written first and removed last, so a load that breaks leaves a store closed to changes.
    """
    documents = _open(path, passphrase)
    _refuse_target(conn)
    marks.mark_loading(conn)
    whole.empty(conn)
    whole.fill(conn, documents)
    if any(map(any, _compare(conn, documents).values())):
        raise CopyRefused("the loaded store differs from the file and stays closed to changes, load it again")
    if live:
        marks.clear_not_live(conn)
    else:
        marks.put_not_live(conn, None, since=now)
    marks.clear_loading(conn)
    return {name: len(found) for name, found in documents.items()}


def check_copy(conn: store.Connection, path: Path, passphrase: str) -> dict[str, tuple[int, int, int]]:
    """(missing, extra, different) per collection, comparing the store with the file."""
    return _compare(conn, _open(path, passphrase))
