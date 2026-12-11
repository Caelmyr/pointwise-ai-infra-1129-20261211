"""Own the lifecycle of source media, staged packages and listener receipts."""
from contextlib import contextmanager

from reelbench.pcm import api as pcm

from .storage import catalog, connect, item, load_version, put_once, transaction


class Vault:
    def __init__(self, database):
        self.database = database

    @contextmanager
    def open(self, writing=False):
        connection = connect(self.database)
        try:
            with transaction(connection, writing):
                yield Records(connection)
        finally:
            connection.close()


class Records:
    def __init__(self, connection):
        self.connection = connection

    def calibrations(self):
        return catalog(self.connection, 'SELECT document FROM references_by_edition ORDER BY edition')

    def calibration(self, edition):
        return item(self.connection, 'SELECT document FROM references_by_edition WHERE edition=?', edition)

    def calibrate(self, doc):
        edition = doc['edition']
        return put_once(self.connection, self.calibration(edition), doc,
                        'INSERT INTO references_by_edition VALUES (?,?)', edition)

    def span(self, name):
        return item(self.connection, 'SELECT document FROM spans WHERE name=?', name)

    def spans(self, name):
        return catalog(self.connection, 'SELECT document FROM spans WHERE reel=? ORDER BY start', name)

    def append(self, doc):
        name, reel, frame = doc['name'], doc['reel'], doc['start']
        if self.receipt_for(reel) is not None:
            raise pcm.Conflict('the listener already closed this reel')
        return put_once(self.connection, self.span(name), doc,
                        'INSERT INTO spans VALUES (?,?,?,?)', name, reel, frame)

    def package(self, authorization):
        return item(self.connection, 'SELECT document FROM staging WHERE authorization=?', authorization)

    def stage(self, doc):
        authorization = doc['authorization']
        return put_once(self.connection, self.package(authorization), doc,
                        'INSERT INTO staging VALUES (?,?,?)', authorization, doc['offer']['reel'])

    def receipt_for(self, reel):
        return item(self.connection, 'SELECT document FROM intake WHERE reel=?', reel)

    def receive(self, receipt):
        reel = receipt['reel']
        return put_once(self.connection, self.receipt_for(reel), receipt,
                        'INSERT INTO intake VALUES (?,?,?)', receipt['authorization'], reel)

    def prepared_for(self, reel):
        return catalog(self.connection, 'SELECT document FROM staging WHERE reel=? ORDER BY authorization', reel)

    def inventory(self):
        rows = self.connection.execute('''
          SELECT spans.reel, COUNT(spans.name), intake.authorization
            FROM spans LEFT JOIN intake ON spans.reel=intake.reel
            GROUP BY spans.reel ORDER BY spans.reel
        ''')
        return [{'reel': name, 'spans': count, 'received': claim is not None} for name, count, claim in rows]

    def health(self):
        count = self.connection.execute('SELECT count(*) FROM staging').fetchone()[0]
        received = self.connection.execute('SELECT count(*) FROM intake').fetchone()[0]
        return {'status': 'ok', 'staged': count, 'received': received, **load_version(self.connection)}

    def counters(self):
        result = {}
        for table in ('references_by_edition', 'spans', 'staging', 'intake'):
            query = f'SELECT count(*) FROM {table}'
            result[table] = self.connection.execute(query).fetchone()[0]
        return result

    def prepared_summary(self, reel):
        closed = self.receipt_for(reel)
        packages = self.prepared_for(reel)
        return {
            'reel': reel,
            'staged': len(packages),
            'received': closed is not None,
            'accepted_authorization': closed['authorization'] if closed else None,
        }

    def completed(self):
        return catalog(self.connection, 'SELECT document FROM intake ORDER BY reel')

    def check(self):
        row, = self.connection.execute('PRAGMA quick_check').fetchone()
        if row != 'ok':
            raise pcm.Conflict('local recording ledger failed an integrity check')
        return {'integrity': row, 'records': self.counters()}
