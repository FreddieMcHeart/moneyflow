"""What the tests of the copy and of the marks share: the whole store as text, and copy files built from the spec."""

import base64
import json
import os
from datetime import date, datetime
from functools import cache

from bson import json_util
from bson.codec_options import CodecOptions
from bson.raw_bson import RawBSONDocument
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from moneyflow.services.demo import load_demo
from moneyflow.storage import mongo

REFUSAL = "This is a copy, changes are off"
PASSPHRASE = "made-up-passphrase-of-kim"
MAGIC = b"MFCOPY1\n"
NOW = datetime(2026, 2, 10, 12, 0)
ADDRESS = "https://moneyflow.example.com"
MARKS = ("not_live", "loading")


def canonical(document) -> str:
    """The text of a document that tells int32 from int64 and 1.0 from 1.00."""
    return json_util.dumps(document, json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True)


def whole_store(conn, *, marks: bool = True) -> dict[str, list[str]]:
    """Every collection that has documents, as sorted canonical texts."""
    found = {}
    for name in conn.db.list_collection_names():
        texts = sorted(
            canonical(d) for d in conn.db[name].find()
            if marks or not (name == "build_state" and d["_id"] in MARKS))
        if texts:
            found[name] = texts
    return found


def wipe(conn) -> None:
    for name in mongo.COLLECTIONS:
        conn.db[name].delete_many({})


_DEMO: dict[str, list[RawBSONDocument]] = {}


def put_demo(conn) -> None:
    """The demo data of 2026-02-10. It is built once for a run, then the same bytes are put back: a build takes a second."""
    if _DEMO:
        for name, documents in _DEMO.items():
            conn.db[name].insert_many(documents)
        return
    load_demo(conn, date(2026, 2, 10))
    raw = CodecOptions(document_class=RawBSONDocument)
    for name in conn.db.list_collection_names():
        if documents := list(conn.db.get_collection(name, codec_options=raw).find()):
            _DEMO[name] = documents


def put_mark(conn, mark: str = "not_live", live_at: str | None = None) -> None:
    """The mark as the spec stores it."""
    document = {"_id": mark}
    if mark == "not_live":
        document |= {"live_at": live_at, "since": NOW}
    conn.db.build_state.insert_one(document)


def mark_of(conn, mark: str = "not_live") -> dict | None:
    return conn.db.build_state.find_one({"_id": mark})


@cache  # a key takes a third of a second
def _key(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode())


def seal(path, lines: list[str], passphrase: str = PASSPHRASE, *, n: int = 2**17, r: int = 8, p: int = 1,
         kdf_n: int | None = None) -> None:
    """A copy file as the spec describes it; salt and nonce are base64 in the header."""
    salt, nonce = b"made-up-salt-16b", os.urandom(12)
    header = {"n": n, "r": r, "p": p, "salt": base64.b64encode(salt).decode(), "nonce": base64.b64encode(nonce).decode()}
    head = MAGIC + json.dumps(header).encode() + b"\n"
    body = "".join(line + "\n" for line in lines).encode()
    path.write_bytes(head + AESGCM(_key(passphrase, salt, kdf_n or n, r, p)).encrypt(nonce, body, head))


def unseal(path, passphrase: str = PASSPHRASE) -> tuple[dict, list[str]]:
    """(header, lines) of a copy file."""
    data = path.read_bytes()
    assert data.startswith(MAGIC)
    end = data.index(b"\n", len(MAGIC)) + 1
    header = json.loads(data[len(MAGIC):end])
    salt, nonce = base64.b64decode(header["salt"]), base64.b64decode(header["nonce"])
    key = _key(passphrase, salt, header["n"], header["r"], header["p"])
    return header, AESGCM(key).decrypt(nonce, data[end:], data[:end]).decode().splitlines()


def lines_of(conn, *, version: int = 1, miscount: int = 0) -> list[str]:
    """The lines of a copy of the store: the first line, then one per document."""
    counts = {name: conn.db[name].count_documents({}) for name in mongo.COLLECTIONS}
    documents = [
        '{"c": %s, "d": %s}' % (json.dumps(name), canonical(d))
        for name in mongo.COLLECTIONS for d in conn.db[name].find()
        if not (name == "build_state" and d["_id"] in MARKS)]
    for mark in MARKS:
        counts["build_state"] -= mark_of(conn, mark) is not None
    counts["accounts"] += miscount
    first = {"format": version, "app": "0.0.0", "at": NOW.isoformat(), "counts": counts}
    return [json.dumps(first), *documents]
