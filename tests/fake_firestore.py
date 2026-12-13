"""A tiny in-memory stand-in for the Firestore client, for tests only.

Supports what the review services use: collection/document references,
get/set/update/delete, stream, auto ids, batches, and SERVER_TIMESTAMP.
"""

import itertools
from datetime import datetime, timedelta, timezone

from firebase_admin import firestore

_ids = itertools.count(1)
_clock = itertools.count()


def _resolve(data: dict) -> dict:
    """Replace SERVER_TIMESTAMP with increasing times so ordering is testable."""
    base = datetime(2026, 12, 13, tzinfo=timezone.utc)
    return {
        key: base + timedelta(seconds=next(_clock)) if value is firestore.SERVER_TIMESTAMP else value
        for key, value in data.items()
    }


class Snapshot:
    def __init__(self, reference, data):
        self.reference = reference
        self.id = reference.id
        self._data = data

    @property
    def exists(self):
        return self._data is not None

    def to_dict(self):
        return None if self._data is None else dict(self._data)


class DocumentRef:
    def __init__(self, db, path):
        self._db = db
        self.path = path
        self.id = path[-1]

    def collection(self, name):
        return CollectionRef(self._db, self.path + (name,))

    def get(self):
        return Snapshot(self, self._db.docs.get(self.path))

    def set(self, data):
        self._db.docs[self.path] = _resolve(data)

    def update(self, data):
        if self.path not in self._db.docs:
            raise KeyError(f"No document to update: {'/'.join(self.path)}")
        self._db.docs[self.path].update(_resolve(data))

    def delete(self):
        self._db.docs.pop(self.path, None)


class CollectionRef:
    def __init__(self, db, path):
        self._db = db
        self.path = path

    def document(self, doc_id=None):
        return DocumentRef(self._db, self.path + (doc_id or f"auto{next(_ids)}",))

    def stream(self):
        depth = len(self.path) + 1
        for path in sorted(self._db.docs):
            if len(path) == depth and path[:-1] == self.path:
                yield Snapshot(DocumentRef(self._db, path), self._db.docs[path])


class Batch:
    def __init__(self, db):
        self._db = db
        self._ops = []

    def set(self, ref, data):
        self._ops.append(lambda: ref.set(data))

    def update(self, ref, data):
        self._ops.append(lambda: ref.update(data))

    def delete(self, ref):
        self._ops.append(ref.delete)

    def commit(self):
        self._db.commits += 1
        for op in self._ops:
            op()


class FakeFirestore:
    def __init__(self):
        self.docs = {}
        self.commits = 0

    def collection(self, name):
        return CollectionRef(self, (name,))

    def batch(self):
        return Batch(self)

    def data(self, *path):
        """Stored dict at a slash-free path, e.g. data("cases", "c1")."""
        return self.docs.get(tuple(path))

    def children(self, *path):
        """{doc_id: data} of one collection."""
        depth = len(path) + 1
        return {
            key[-1]: value for key, value in self.docs.items()
            if len(key) == depth and key[:-1] == tuple(path)
        }
