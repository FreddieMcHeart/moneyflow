"""Which URLs name a cloud database (MF-53/T1, spec section 2)."""

from moneyflow.storage import store

CLOUD = {
    "mongodb://x.firestore.goog/db": True,
    "mongodb://X.FIRESTORE.GOOG:443/db": True,
    "mongodb://kim:made-up@x.firestore.goog:443/db?tls=true": True,
    "mongodb://127.0.0.1:27017,x.firestore.goog:443/db": True,
    "mongodb://kim:made#up@x.firestore.goog:443/db?tls=true": True,
    "mongodb://x.firestore.goog./db": True,
    "mongodb://127.0.0.1/db?appname=a@x.firestore.goog": False,
    "mongodb://firestore.goog.example.com/db": False,
    "mongodb://127.0.0.1:27017/db": False,
    "mongodb://127.0.0.1/firestore.goog": False,
}


def test_is_cloud_looks_at_the_hosts():
    assert {url: store.is_cloud(url) for url in CLOUD} == CLOUD
