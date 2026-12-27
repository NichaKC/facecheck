import hashlib
import hmac
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = os.environ.get("FACECHECK_MODE", "demo") != "real"
DATA = Path(os.environ.get("FACECHECK_DATA") or ROOT / "data" / ("demo" if DEMO else "real"))
IMG = DATA / "img"

SCHEMA = """
CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS tokens(token TEXT PRIMARY KEY, role TEXT, sid TEXT, exp REAL);
CREATE TABLE IF NOT EXISTS students(sid TEXT PRIMARY KEY, name TEXT NOT NULL, pin TEXT NOT NULL, created TEXT);
CREATE TABLE IF NOT EXISTS faces(id INTEGER PRIMARY KEY, sid TEXT NOT NULL REFERENCES students(sid) ON DELETE CASCADE, img TEXT, emb BLOB);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, title TEXT, room TEXT, lat REAL, lng REAL, radius INTEGER,
  late_min INTEGER, nrows INTEGER, ncols INTEGER, opened TEXT, closed TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON sessions((1)) WHERE closed IS NULL;
CREATE TABLE IF NOT EXISTS attendance(session INTEGER REFERENCES sessions(id) ON DELETE CASCADE,
  sid TEXT REFERENCES students(sid) ON DELETE CASCADE, status TEXT, method TEXT, score REAL, img TEXT, emb BLOB,
  seat_row INTEGER, seat_col INTEGER, distance INTEGER, seen TEXT, note TEXT, at TEXT, PRIMARY KEY(session, sid));
CREATE TABLE IF NOT EXISTS sightings(id INTEGER PRIMARY KEY, session INTEGER REFERENCES sessions(id) ON DELETE CASCADE,
  cx REAL, cy REAL, sid TEXT, level TEXT, emb BLOB);
"""


@contextmanager
def db():
    c = sqlite3.connect(DATA / "facecheck.db", timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        with c:
            yield c
    finally:
        c.close()


def init():
    IMG.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)


def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_pw(pw: str, stored: str) -> bool:
    salt, h = stored.split(":")
    return hmac.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), h)
