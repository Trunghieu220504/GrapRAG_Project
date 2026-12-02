import contextlib
import json
import re
import sqlite3
import uuid
from pathlib import Path
from backend.entities import canonical_key, clean_name, is_front_matter, is_noise, normalize_type, tidy


STALE_KEYS = ('communities_stale', 'vectors_stale')


def uid():
    return uuid.uuid4().hex


def validate_project_id(value):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', value):
        raise ValueError('Invalid project ID')
    return value


SCHEMA = '''
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,name TEXT,hash TEXT UNIQUE,ext TEXT);
CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY,document_id TEXT REFERENCES documents(id),
 ordinal INTEGER,page INTEGER,text TEXT,processed INTEGER DEFAULT 0,UNIQUE(document_id,ordinal));
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id UNINDEXED,text);
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY,name TEXT,normalized TEXT UNIQUE,type TEXT,description TEXT);
CREATE TABLE IF NOT EXISTS entity_evidence(entity_id TEXT,chunk_id TEXT,quote TEXT,PRIMARY KEY(entity_id,chunk_id));
CREATE TABLE IF NOT EXISTS relationships(id TEXT PRIMARY KEY,source TEXT,target TEXT,relation TEXT,UNIQUE(source,target,relation));
CREATE TABLE IF NOT EXISTS relationship_evidence(relationship_id TEXT,chunk_id TEXT,quote TEXT,PRIMARY KEY(relationship_id,chunk_id));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,document_id TEXT,status TEXT,stage TEXT,done INTEGER DEFAULT 0,total INTEGER DEFAULT 0,error TEXT);
CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY,title TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,conversation_id TEXT,role TEXT,content TEXT,payload TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS communities(id TEXT PRIMARY KEY,parent_id TEXT,level INTEGER,nodes TEXT,report TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS extraction_errors(chunk_id TEXT PRIMARY KEY,error TEXT NOT NULL,attempts INTEGER DEFAULT 1);
'''


class ProjectStore:
    def __init__(self, root, project_id):
        self.project_id = validate_project_id(project_id)
        root = Path(root).resolve()
        self.path = root / project_id
        if self.path.exists() and self.path.resolve().parent != root:
            raise ValueError('Invalid project path')
        self.path.mkdir(parents=True, exist_ok=True)
        for name in ('documents', 'vectors'):
            directory = self.path / name
            if directory.exists() and directory.resolve().parent != self.path.resolve():
                raise ValueError('Invalid data directory')
            directory.mkdir(exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)
            db.execute('PRAGMA user_version=1')

    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.path / 'project.sqlite', timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def rows(self, sql, args=()):
        with self.db() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def execute(self, sql, args=()):
        with self.db() as db:
            db.execute(sql, args)

    def add_document(self, name, digest, ext):
        old = self.rows('SELECT id FROM documents WHERE hash=?', (digest,))
        if old:
            return old[0]['id']
        identifier = uid()
        self.execute('INSERT INTO documents VALUES(?,?,?,?)', (identifier, name, digest, ext))
        return identifier

    def documents(self):
        return self.rows('''SELECT d.*,COUNT(c.id) chunks,COALESCE(SUM(c.processed),0) processed
            FROM documents d LEFT JOIN chunks c ON c.document_id=d.id GROUP BY d.id''')

    @staticmethod
    def mark_stale(db):
        """Communities and vectors are derived from the graph and chunks; any change there outdates them."""
        db.executemany('INSERT OR REPLACE INTO meta VALUES(?,?)', [(key, 'true') for key in STALE_KEYS])

    def stale(self):
        return {key.replace('_stale', ''): bool(self.meta(key)) for key in STALE_KEYS}

    def clear_stale(self, key):
        self.execute('DELETE FROM meta WHERE key=?', (key,))

    def add_chunks(self, doc_id, chunks):
        with self.db() as db:
            if chunks:
                self.mark_stale(db)
            for index, chunk in enumerate(chunks):
                identifier = uid()
                result = db.execute('INSERT OR IGNORE INTO chunks(id,document_id,ordinal,page,text) VALUES(?,?,?,?,?)',
                                    (identifier, doc_id, index, chunk.get('page'), chunk['text']))
                if result.rowcount:
                    db.execute('INSERT INTO chunks_fts VALUES(?,?)', (identifier, chunk['text']))

    def chunks(self, doc_id=None):
        sql = 'SELECT c.*,d.name document_name FROM chunks c JOIN documents d ON d.id=c.document_id'
        return self.rows(sql + (' WHERE c.document_id=?' if doc_id else '') + ' ORDER BY c.document_id,c.ordinal',
                         (doc_id,) if doc_id else ())

    def checkpoint_page(self, doc_id, page, chunks):
        key = 'parsed_pages_' + doc_id
        with self.db() as db:
            row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            completed = json.loads(row['value']) if row else []
            if page in completed:
                return
            ordinal = db.execute('SELECT COALESCE(MAX(ordinal),-1)+1 FROM chunks WHERE document_id=?', (doc_id,)).fetchone()[0]
            for offset, chunk in enumerate(chunks):
                identifier = uid()
                db.execute('INSERT INTO chunks(id,document_id,ordinal,page,text) VALUES(?,?,?,?,?)',
                           (identifier, doc_id, ordinal+offset, page, chunk['text']))
                db.execute('INSERT INTO chunks_fts VALUES(?,?)', (identifier, chunk['text']))
            completed.append(page)
            db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(completed)))
            if chunks:
                self.mark_stale(db)

    def chunk(self, identifier):
        result = self.rows('SELECT c.*,d.name document_name FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id=?', (identifier,))
        return result[0] if result else None

    def graph(self):
        return {'nodes': self.rows('SELECT * FROM entities ORDER BY name'),
                'edges': self.rows('SELECT * FROM relationships ORDER BY id')}

    def save_extraction(self, chunk_id, data):
        if not self.chunk(chunk_id):
            raise ValueError('Chunk does not belong to this project')
        with self.db() as db:
            ids = {}
            for item in data['entities']:
                normalized = canonical_key(item['name'], item['type'])
                legacy = ' '.join(item['name'].casefold().split())  # rows written before canonical keys
                old = db.execute('SELECT id FROM entities WHERE normalized IN (?,?)', (normalized, legacy)).fetchone()
                identifier = old['id'] if old else uid()
                ids[item['name']] = identifier
                db.execute('INSERT OR IGNORE INTO entities VALUES(?,?,?,?,?)',
                           (identifier, item['name'], normalized, item['type'], item['description']))
                db.execute('INSERT OR REPLACE INTO entity_evidence VALUES(?,?,?)', (identifier, chunk_id, item['evidence']))
            for item in data['relationships']:
                args = (ids[item['source']], ids[item['target']], item['relation'])
                old = db.execute('SELECT id FROM relationships WHERE source=? AND target=? AND relation=?', args).fetchone()
                identifier = old['id'] if old else uid()
                db.execute('INSERT OR IGNORE INTO relationships VALUES(?,?,?,?)', (identifier, *args))
                db.execute('INSERT OR REPLACE INTO relationship_evidence VALUES(?,?,?)', (identifier, chunk_id, item['evidence']))
            db.execute('UPDATE chunks SET processed=1 WHERE id=?', (chunk_id,))
            self.mark_stale(db)

    def chunk_entities(self, chunk_id):
        return self.rows('''SELECT e.id,e.name,e.type FROM entities e JOIN entity_evidence v ON e.id=v.entity_id
            WHERE v.chunk_id=? ORDER BY e.name''', (chunk_id,))

    def save_relationships(self, chunk_id, relationships):
        """Add relationships between entities already extracted from this chunk (no entity changes)."""
        if not self.chunk(chunk_id):
            raise ValueError('Chunk does not belong to this project')
        added = 0
        with self.db() as db:
            ids = {r['name']: r['id'] for r in db.execute(
                'SELECT e.id,e.name FROM entities e JOIN entity_evidence v ON e.id=v.entity_id WHERE v.chunk_id=?', (chunk_id,))}
            for item in relationships:
                if item['source'] not in ids or item['target'] not in ids or item['source'] == item['target']:
                    continue
                args = (ids[item['source']], ids[item['target']], item['relation'])
                old = db.execute('SELECT id FROM relationships WHERE source=? AND target=? AND relation=?', args).fetchone()
                identifier = old['id'] if old else uid()
                added += 0 if old else 1
                db.execute('INSERT OR IGNORE INTO relationships VALUES(?,?,?,?)', (identifier, *args))
                db.execute('INSERT OR REPLACE INTO relationship_evidence VALUES(?,?,?)', (identifier, chunk_id, item['evidence']))
        return added

    def consolidate_entities(self, dry_run=False):
        """Drop extraction noise and merge surface variants of the same entity, keeping all evidence.

        Safe to repeat. With dry_run the transaction is rolled back and only the report is returned.
        """
        report = {'front_matter_chunks': 0, 'noise': [], 'merged': [], 'renamed': 0, 'relationships_dropped': 0}
        with self.db() as db:
            def remove_entities(identifiers):
                for identifier in identifiers:
                    touching = [r['id'] for r in db.execute(
                        'SELECT id FROM relationships WHERE source=? OR target=?', (identifier, identifier))]
                    for rid in touching:
                        db.execute('DELETE FROM relationship_evidence WHERE relationship_id=?', (rid,))
                        db.execute('DELETE FROM relationships WHERE id=?', (rid,))
                    report['relationships_dropped'] += len(touching)
                    db.execute('DELETE FROM entity_evidence WHERE entity_id=?', (identifier,))
                    db.execute('DELETE FROM entities WHERE id=?', (identifier,))

            front = [r['id'] for r in db.execute('SELECT id,text FROM chunks') if is_front_matter(r['text'])]
            for chunk_id in front:
                db.execute('DELETE FROM entity_evidence WHERE chunk_id=?', (chunk_id,))
                db.execute('DELETE FROM relationship_evidence WHERE chunk_id=?', (chunk_id,))
            report['front_matter_chunks'] = len(front)
            db.execute('DELETE FROM relationships WHERE id NOT IN (SELECT relationship_id FROM relationship_evidence)')

            degree = {}
            for r in db.execute('SELECT source,target FROM relationships'):
                for end in (r['source'], r['target']):
                    degree[end] = degree.get(end, 0) + 1
            rows = [dict(r) for r in db.execute(
                'SELECT e.id,e.name,e.type,(SELECT COUNT(*) FROM entity_evidence v WHERE v.entity_id=e.id) n FROM entities e')]
            for r in rows:
                r['type'] = normalize_type(tidy(r['name']), r['type'])
            noise = [r for r in rows if not r['n'] or is_noise(r['name'], r['type'])]
            report['noise'] = [{'name': r['name'], 'type': r['type'], 'degree': degree.get(r['id'], 0)} for r in noise]
            remove_entities([r['id'] for r in noise])
            noise_ids = {r['id'] for r in noise}

            groups = {}
            for r in rows:
                if r['id'] not in noise_ids:
                    r['clean'] = clean_name(r['name'])
                    groups.setdefault(canonical_key(r['clean'], r['type']), []).append(r)
            # Free the unique column first so reassigning keys cannot collide mid-way.
            db.execute('UPDATE entities SET normalized=id')
            for key, members in groups.items():
                # Prefer a name that already is the canonical form ("Ho Chi Minh") over an alias ("Nguoi").
                keep = max(members, key=lambda r: (canonical_key(r['clean']) == key, r['n'], -len(r['clean'])))
                for dup in members:
                    if dup is keep:
                        continue
                    report['merged'].append({'from': dup['name'], 'into': keep['name'], 'type': dup['type']})
                    db.execute('UPDATE OR IGNORE entity_evidence SET entity_id=? WHERE entity_id=?', (keep['id'], dup['id']))
                    db.execute('DELETE FROM entity_evidence WHERE entity_id=?', (dup['id'],))
                    for rel in [dict(x) for x in db.execute(
                            'SELECT * FROM relationships WHERE source=? OR target=?', (dup['id'], dup['id']))]:
                        source = keep['id'] if rel['source'] == dup['id'] else rel['source']
                        target = keep['id'] if rel['target'] == dup['id'] else rel['target']
                        twin = db.execute('SELECT id FROM relationships WHERE source=? AND target=? AND relation=? AND id<>?',
                                          (source, target, rel['relation'], rel['id'])).fetchone()
                        if source == target:
                            db.execute('DELETE FROM relationship_evidence WHERE relationship_id=?', (rel['id'],))
                            db.execute('DELETE FROM relationships WHERE id=?', (rel['id'],))
                            report['relationships_dropped'] += 1
                        elif twin:
                            db.execute('UPDATE OR IGNORE relationship_evidence SET relationship_id=? WHERE relationship_id=?',
                                       (twin['id'], rel['id']))
                            db.execute('DELETE FROM relationship_evidence WHERE relationship_id=?', (rel['id'],))
                            db.execute('DELETE FROM relationships WHERE id=?', (rel['id'],))
                        else:
                            db.execute('UPDATE relationships SET source=?,target=? WHERE id=?', (source, target, rel['id']))
                    db.execute('DELETE FROM entities WHERE id=?', (dup['id'],))
                if keep['clean'] != keep['name']:
                    report['renamed'] += 1
                db.execute('UPDATE entities SET normalized=?,name=?,type=? WHERE id=?',
                           (key, keep['clean'], keep['type'], keep['id']))
            if dry_run:
                db.rollback()
            else:
                self.mark_stale(db)
        return report

    def purge_document(self, doc_id, keep_file=False):
        """Remove a document and everything derived only from it. Shared entities keep their other evidence."""
        with self.db() as db:
            document = db.execute('SELECT * FROM documents WHERE id=?', (doc_id,)).fetchone()
            if not document:
                raise ValueError('Document not found')
            chunk_ids = [r['id'] for r in db.execute('SELECT id FROM chunks WHERE document_id=?', (doc_id,))]
            marks = ','.join('?' * len(chunk_ids))
            if chunk_ids:
                for sql in ('DELETE FROM entity_evidence WHERE chunk_id IN (%s)',
                            'DELETE FROM relationship_evidence WHERE chunk_id IN (%s)',
                            'DELETE FROM extraction_errors WHERE chunk_id IN (%s)',
                            'DELETE FROM chunks_fts WHERE id IN (%s)'):
                    db.execute(sql % marks, chunk_ids)
            db.execute('DELETE FROM chunks WHERE document_id=?', (doc_id,))
            db.execute('DELETE FROM relationships WHERE id NOT IN (SELECT relationship_id FROM relationship_evidence)')
            db.execute('''DELETE FROM relationships WHERE source NOT IN (SELECT entity_id FROM entity_evidence)
                OR target NOT IN (SELECT entity_id FROM entity_evidence)''')
            db.execute('DELETE FROM relationship_evidence WHERE relationship_id NOT IN (SELECT id FROM relationships)')
            db.execute('DELETE FROM entities WHERE id NOT IN (SELECT entity_id FROM entity_evidence)')
            db.execute('DELETE FROM jobs WHERE document_id=?', (doc_id,))
            db.execute('DELETE FROM meta WHERE key LIKE ?', ('%_' + doc_id,))     # scope_, parse_*, parsed_pages_, ...
            if not keep_file:
                db.execute('DELETE FROM documents WHERE id=?', (doc_id,))
            self.mark_stale(db)
        if not keep_file:
            for path in (self.path / 'documents').glob(doc_id + '.*'):
                path.unlink(missing_ok=True)
        for path in (self.path / 'page_cache').glob(doc_id + '-*.jpg'):
            path.unlink(missing_ok=True)
        return {'chunks_removed': len(chunk_ids), 'name': document['name']}

    def delete_conversation(self, conversation_id):
        with self.db() as db:
            db.execute('DELETE FROM messages WHERE conversation_id=?', (conversation_id,))
            return db.execute('DELETE FROM conversations WHERE id=?', (conversation_id,)).rowcount

    def evidence_graph(self, chunk_id):
        return {'nodes': self.rows('SELECT e.*,v.quote FROM entities e JOIN entity_evidence v ON e.id=v.entity_id WHERE v.chunk_id=?', (chunk_id,)),
                'edges': self.rows('SELECT e.*,v.quote FROM relationships e JOIN relationship_evidence v ON e.id=v.relationship_id WHERE v.chunk_id=?', (chunk_id,))}

    def extraction_errors(self, doc_id):
        return self.rows('''SELECT e.*,c.page,c.document_id FROM extraction_errors e
            JOIN chunks c ON c.id=e.chunk_id WHERE c.document_id=? AND c.processed=0 ORDER BY c.ordinal''', (doc_id,))

    def extraction_audit(self, doc_id):
        return self.rows('''SELECT e.*,c.page,c.document_id,c.processed FROM extraction_errors e
            JOIN chunks c ON c.id=e.chunk_id WHERE c.document_id=? ORDER BY c.ordinal''', (doc_id,))

    def record_extraction_error(self, chunk_id, error):
        self.execute('''INSERT INTO extraction_errors(chunk_id,error) VALUES(?,?)
            ON CONFLICT(chunk_id) DO UPDATE SET error=excluded.error,attempts=extraction_errors.attempts+1''',
            (chunk_id, str(error)[:1600]))

    def meta(self, key, value=None):
        if value is not None:
            self.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))
        rows = self.rows('SELECT value FROM meta WHERE key=?', (key,))
        return json.loads(rows[0]['value']) if rows else None
