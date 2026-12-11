"""Create the recording shop database and serialize each work action."""
from contextlib import contextmanager
import json
import sqlite3

from reelbench.pcm import api as pcm


SCHEMA = '''
CREATE TABLE IF NOT EXISTS references_by_edition (
    edition TEXT PRIMARY KEY, document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spans (
    name TEXT PRIMARY KEY, reel TEXT NOT NULL, start INTEGER NOT NULL,
    document TEXT NOT NULL, UNIQUE (reel, start)
);
CREATE TABLE IF NOT EXISTS staging (
    authorization TEXT PRIMARY KEY, reel TEXT NOT NULL, document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intake (
    authorization TEXT PRIMARY KEY REFERENCES staging(authorization),
    reel TEXT NOT NULL UNIQUE, document TEXT NOT NULL
);
'''


def connect(path):
    connection = sqlite3.connect(path, isolation_level=None, timeout=4)
    connection.execute('PRAGMA foreign_keys = ON')
    connection.execute('PRAGMA journal_mode = WAL')
    try:
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise pcm.Conflict(f'unsupported recording ledger version {version}')
        connection.executescript(SCHEMA)
        if not version:
            connection.execute('PRAGMA user_version = 1')
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def transaction(connection, writing):
    connection.execute('BEGIN IMMEDIATE' if writing else 'BEGIN')
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()


def item(connection, statement, *keys):
    row = connection.execute(statement, keys).fetchone()
    return json.loads(row[0]) if row is not None else None


def catalog(connection, statement, *keys):
    rows = connection.execute(statement, keys)
    return [json.loads(row[0]) for row in rows]


def put_once(connection, existing, value, statement, *keys):
    if existing is not None:
        if value != existing:
            raise pcm.Conflict('identity reused with different content')
        return False
    connection.execute(statement, (*keys, pcm.canonical(value)))
    return True


def load_version(database):
    """Provide the local format identifier for operational status."""
    current = database.execute('PRAGMA user_version').fetchone()[0]
    mode = database.execute('PRAGMA journal_mode').fetchone()[0]
    return {'schema_version': current, 'journal_mode': mode}
