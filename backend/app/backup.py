"""Read-only database snapshot for the owner to keep safe.

Uses SQLite's online backup, so the copy is consistent even while the shop is using the app.
Restoring is deliberately not here: it would replace live data, so it stays a manual step.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile

from .store import Store


def snapshot_bytes(store: Store) -> bytes:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        dest = sqlite3.connect(path)
        try:
            with store.lock:
                store.conn.backup(dest)
        finally:
            dest.close()
        with open(path, "rb") as handle:
            return handle.read()
    finally:
        os.remove(path)