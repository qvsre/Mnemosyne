"""Local storage and retrieval for Mnemosyne. No network access."""
import math
import base64
import binascii
import stat
import json
import heapq
import os
import re
import sqlite3
import time
from collections import Counter, OrderedDict
from pathlib import Path

MAX_TEXT = 2_000_000
VECTOR_CACHE_BUDGET = 4_000_000
MAX_GRAPH_EDGES = 50_000
MAX_GRAPH_TEXT = 4_000_000
MAX_RELATED_CANDIDATES = 1_000
MAX_RELATED_TEXT = 4_000_000
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
LINK = re.compile(r"\[\[([^\]\n]{1,200})\]\]")


def words(s):
    return TOKEN.findall(s.casefold())


def read_regular_file(path, limit):
    """Read a bounded regular file, rejecting symlinks where the OS permits."""
    flags=os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0)
    fd=os.open(os.fspath(path),flags)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>limit: raise ValueError('File must be a regular file within the size limit.')
        data=stream.read(limit+1)
    if len(data)>limit: raise ValueError('File exceeds the size limit.')
    return data


def vector(s):
    return Counter(words(s))


def vector_similarity(a, b):
    if not a or not b: return 0.0
    return sum(n * b.get(k, 0) for k, n in a.items()) / math.sqrt(sum(n*n for n in a.values()) * sum(n*n for n in b.values()))


def similarity(a, b):
    return vector_similarity(vector(a),vector(b))


class Vault:
    def __init__(self, path):
        self.path = Path(path) if path is not None else None
        self._vector_cache=OrderedDict()
        self._vector_cache_size=0
        if self.path is not None:
            if self.path.is_symlink(): raise ValueError('Vault path must not be a symbolic link.')
            try:
                fd=os.open(os.fspath(self.path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                os.close(fd)
            except FileExistsError:
                pass
        self.db = sqlite3.connect(str(self.path) if self.path is not None else ':memory:')
        self.db.execute('PRAGMA temp_store=MEMORY')
        try:
            self.db.execute('PRAGMA foreign_keys=ON')
            version=self.db.execute('PRAGMA user_version').fetchone()[0]
            tables={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if version not in (0,1,2,3,4): raise ValueError('This vault was created by an unsupported version of Mnemosyne.')
            if version==0 and tables: raise ValueError('This is not an empty Mnemosyne vault.')
            if version in (1,2,3,4) and not {'notes','revisions','feedback','notes_fts'}.issubset(tables): raise ValueError('Vault schema is incomplete.')
            if version in (2,3,4) and 'attachments' not in tables: raise ValueError('Vault schema is incomplete.')
            if version in (3,4) and 'memory_signals' not in tables: raise ValueError('Vault schema is incomplete.')
            if version==4 and 'relationship_events' not in tables: raise ValueError('Vault schema is incomplete.')
            self.db.execute('PRAGMA journal_mode=WAL')
            if version==0:
                self.db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE notes(id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, folder TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '', updated REAL NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE revisions(id INTEGER PRIMARY KEY, note_id INTEGER NOT NULL REFERENCES notes(id), title TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE feedback(a INTEGER NOT NULL REFERENCES notes(id), b INTEGER NOT NULL REFERENCES notes(id), value INTEGER NOT NULL CHECK(value IN (-1,1)), PRIMARY KEY(a,b));
                CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, tags, content='notes', content_rowid='id');
                CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN INSERT INTO notes_fts(rowid,title,body,tags) VALUES(new.id,new.title,new.body,new.tags); END;
                CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES('delete',old.id,old.title,old.body,old.tags); END;
                CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES('delete',old.id,old.title,old.body,old.tags); INSERT INTO notes_fts(rowid,title,body,tags) VALUES(new.id,new.title,new.body,new.tags); END;
                PRAGMA user_version=1;
                COMMIT;
                """)
                version=1
            if version==1:
                self.db.executescript("""
                BEGIN IMMEDIATE;
                ALTER TABLE revisions ADD COLUMN folder TEXT;
                ALTER TABLE revisions ADD COLUMN tags TEXT;
                CREATE TABLE attachments(id INTEGER PRIMARY KEY, note_id INTEGER NOT NULL REFERENCES notes(id), name TEXT NOT NULL, data BLOB NOT NULL, created REAL NOT NULL);
                CREATE INDEX attachments_note ON attachments(note_id);
                PRAGMA user_version=2;
                COMMIT;
                """)
                version=2
            if version==2:
                self.db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE memory_signals(note_id INTEGER PRIMARY KEY REFERENCES notes(id), accesses INTEGER NOT NULL DEFAULT 0, last_accessed REAL NOT NULL DEFAULT 0, importance INTEGER NOT NULL DEFAULT 0);
                PRAGMA user_version=3;
                COMMIT;
                """)
                version=3
            if version==3:
                self.db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE relationship_events(id INTEGER PRIMARY KEY, a INTEGER NOT NULL REFERENCES notes(id), b INTEGER NOT NULL REFERENCES notes(id), value INTEGER NOT NULL CHECK(value IN (-1,1)), created REAL NOT NULL, CHECK(a<b));
                CREATE INDEX relationship_events_notes ON relationship_events(a,b);
                PRAGMA user_version=4;
                COMMIT;
                """)
        except BaseException:
            self.db.close()
            raise

    def save(self, title, body, folder='', tags='', note_id=None, expected_updated=None):
        title, body, folder, tags = title.strip(), body, folder.strip(), tags.strip()
        if not title or len(title)>200 or len(body)>MAX_TEXT or len(folder)>500 or len(tags)>1000: raise ValueError('Title required; input exceeds limits.')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if note_id is None:
                cur=self.db.execute('INSERT INTO notes(title,body,folder,tags,updated) VALUES(?,?,?,?,?)',(title,body,folder,tags,time.time()))
                note_id=cur.lastrowid
            else:
                row=self.get(note_id)
                if not row: raise ValueError('Note not found.')
                if expected_updated is not None and expected_updated != row['updated']: raise ValueError('This note changed in another window. Copy your unsaved changes before reopening the vault.')
                if (title,body,folder,tags)==(row['title'],row['body'],row['folder'],row['tags']): return note_id
                self.db.execute('UPDATE notes SET title=?,body=?,folder=?,tags=?,updated=? WHERE id=?',(title,body,folder,tags,max(time.time(),math.nextafter(row['updated'],math.inf)),note_id))
            self.db.execute('INSERT INTO revisions(note_id,title,body,created,folder,tags) VALUES(?,?,?,?,?,?)',(note_id,title,body,time.time(),folder,tags))
        return note_id

    def get(self, note_id):
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT * FROM notes WHERE id=?',(note_id,)).fetchone()

    def notes(self, deleted=False):
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT * FROM notes WHERE deleted=? ORDER BY updated DESC',(int(deleted),)).fetchall()

    def notes_summary(self, deleted=False):
        """List note metadata without fetching potentially large bodies."""
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT id,title,folder,tags,updated,deleted FROM notes WHERE deleted=? ORDER BY updated DESC',(int(deleted),)).fetchall()

    def semantic_snapshot(self, note_ids):
        """Fetch bounded body prefixes for a selected set of active notes."""
        ids=list(note_ids)
        if len(ids)>200 or any(type(nid) is not int or nid<1 for nid in ids): raise ValueError('Semantic scope must contain at most 200 valid note IDs.')
        if not ids: return []
        unique=list(dict.fromkeys(ids)); placeholders=','.join('?' for _ in unique)
        self.db.row_factory=sqlite3.Row
        rows=self.db.execute('SELECT id,title,substr(body,1,200000) AS body FROM notes WHERE deleted=0 AND id IN ('+placeholders+')',unique).fetchall()
        by_id={row['id']:row for row in rows}
        return [by_id[nid] for nid in unique if nid in by_id]

    def analysis_sample(self, limit=100, text_limit=40_000):
        """Read bounded prefixes for heuristic analysis without loading whole vaults."""
        if type(limit) is not int or not 1<=limit<=100 or type(text_limit) is not int or not 1<=text_limit<=40_000:
            raise ValueError('Invalid analysis limits.')
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT id,title,substr(body,1,?) AS body FROM notes WHERE deleted=0 ORDER BY updated DESC LIMIT ?',(text_limit,limit)).fetchall()

    def trash(self, note_id, deleted=True):
        with self.db: self.db.execute('UPDATE notes SET deleted=?,updated=? WHERE id=?',(int(deleted),time.time(),note_id))

    def purge(self, note_id):
        """Delete a trashed note and dependent rows; this is not secure erasure."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row=self.get(note_id)
            if not row or not row['deleted']: raise ValueError('Only trashed notes can be permanently deleted.')
            self.db.execute('DELETE FROM attachments WHERE note_id=?',(note_id,))
            self.db.execute('DELETE FROM memory_signals WHERE note_id=?',(note_id,))
            self.db.execute('DELETE FROM feedback WHERE a=? OR b=?',(note_id,note_id))
            self.db.execute('DELETE FROM relationship_events WHERE a=? OR b=?',(note_id,note_id))
            self.db.execute('DELETE FROM revisions WHERE note_id=?',(note_id,))
            self.db.execute('DELETE FROM notes WHERE id=? AND deleted=1',(note_id,))
        cached=self._vector_cache.pop(note_id,None)
        if cached: self._vector_cache_size-=cached[2]

    def touch(self, note_id):
        """Record an intentional access when the optional memory model is enabled."""
        if not self.get(note_id): raise ValueError('Note not found.')
        with self.db:
            self.db.execute('INSERT INTO memory_signals(note_id,accesses,last_accessed,importance) VALUES(?,1,?,0) ON CONFLICT(note_id) DO UPDATE SET accesses=min(accesses+1,1000000000),last_accessed=excluded.last_accessed',(note_id,time.time()))

    def set_importance(self, note_id, importance):
        if type(importance) is not int or not 0<=importance<=5 or not self.get(note_id): raise ValueError('Importance must be between 0 and 5 for an existing note.')
        with self.db:
            self.db.execute('INSERT INTO memory_signals(note_id,importance) VALUES(?,?) ON CONFLICT(note_id) DO UPDATE SET importance=excluded.importance',(note_id,importance))

    def clear_memory(self):
        """Remove access statistics and importance settings, without deleting notes."""
        with self.db: self.db.execute('DELETE FROM memory_signals')

    def memory_rerank(self, rows, now=None):
        """Optional, transparent ranking; never deletes or modifies notes."""
        rows=list(rows)
        if not rows: return []
        now=time.time() if now is None else now
        signals={r[0]:(r[1],r[2],r[3]) for r in self.db.execute('SELECT note_id,accesses,last_accessed,importance FROM memory_signals')}
        max_access=max((signals.get(r['id'],(0,0,0))[0] for r in rows),default=0)
        missing={row['id'] for row in rows if 'body' not in row.keys()}
        densities={}
        if missing:
            for nid,body in self.db.execute('SELECT id,body FROM notes WHERE deleted=0'):
                if nid in missing:
                    densities[nid]=sum(1 for _,_match in zip(range(5),LINK.finditer(body)))/5
                    missing.remove(nid)
                    if not missing: break
        def score(index,row):
            accesses,last,importance=signals.get(row['id'],(0,0,0))
            relevance=1-index/max(1,len(rows))
            recent=math.exp(-max(0,now-last)/(90*86400)) if last>0 else 0
            frequency=math.log1p(accesses)/math.log1p(max_access) if max_access else 0
            density=(sum(1 for _,_match in zip(range(5),LINK.finditer(row['body'])))/5 if 'body' in row.keys() else densities.get(row['id'],0))
            return .45*relevance+.2*recent+.15*frequency+.1*density+.1*(importance/5)
        return [row for _,row in sorted(enumerate(rows),key=lambda item:(-score(item[0],item[1]),item[0]))]

    def _search(self, query, limit, summary):
        if type(limit) is not int or not 1<=limit<=200: raise ValueError('Search limit must be between 1 and 200.')
        terms=words(query)[:30]
        if not terms: return []
        expr=' OR '.join('"'+t+'"' for t in terms)
        columns='n.id,n.title,n.folder,n.tags,n.updated,n.deleted' if summary else 'n.*'
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT '+columns+' FROM notes_fts f JOIN notes n ON n.id=f.rowid WHERE notes_fts MATCH ? AND n.deleted=0 ORDER BY bm25(notes_fts) LIMIT ?',(expr,limit)).fetchall()

    def search(self, query, limit=200):
        return self._search(query,limit,False)

    def search_summary(self, query, limit=200):
        return self._search(query,limit,True)

    def _note_vector(self, note):
        """Reuse bounded in-memory vectors until a note's update marker changes."""
        note_id=note['id']; updated=note['updated']; cached=self._vector_cache.get(note_id)
        if cached and cached[0]==updated:
            self._vector_cache.move_to_end(note_id)
            return cached[1]
        value=vector(note['title']+' '+note['body'])
        if cached:
            self._vector_cache_size-=cached[2]
            del self._vector_cache[note_id]
        # A conservative estimate limits both many distinct terms and very long terms.
        cost=sum(128+4*len(term) for term in value)
        if cost<=VECTOR_CACHE_BUDGET:
            while self._vector_cache and (len(self._vector_cache)>=256 or self._vector_cache_size+cost>VECTOR_CACHE_BUDGET):
                _,evicted=self._vector_cache.popitem(last=False); self._vector_cache_size-=evicted[2]
            self._vector_cache[note_id]=(updated,value,cost); self._vector_cache_size+=cost
        return value

    def related(self, note_id):
        note=self.get(note_id)
        if not note or note['deleted']: return []
        source_vector=self._note_vector(note)
        feedbacks={(r[0],r[1]):r[2] for r in self.db.execute('SELECT a,b,value FROM feedback WHERE a=? OR b=?',(note_id,note_id))}
        self.db.row_factory=sqlite3.Row
        best=[]; processed_text=0
        for index,other in enumerate(self.db.execute('SELECT * FROM notes WHERE deleted=0 ORDER BY updated DESC LIMIT ?', (MAX_RELATED_CANDIDATES+1,))):
            if other['id']==note_id: continue
            if index>=MAX_RELATED_CANDIDATES: break
            processed_text+=len(other['body'])
            if processed_text>MAX_RELATED_TEXT: break
            pair=tuple(sorted((note_id,other['id'])))
            feedback=feedbacks.get(pair,0)
            if feedback<0: continue
            score=vector_similarity(source_vector,self._note_vector(other))
            if feedback>0: score=min(1,score+0.25)
            if score<=0.01: continue
            item=(score,-index,other)
            if len(best)<30: heapq.heappush(best,item)
            elif item[:2]>best[0][:2]: heapq.heapreplace(best,item)
        return [(score,row) for score,_,row in sorted(best,key=lambda item:(-item[0],-item[1]))]

    def set_feedback(self, a, b, value):
        if type(a) is not int or type(b) is not int or a==b or type(value) is not int or value not in (-1,1): raise ValueError('Invalid relationship.')
        left,right=sorted((a,b))
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            first,second=self.get(left),self.get(right)
            if not first or not second or first['deleted'] or second['deleted']: raise ValueError('Relationship requires two active notes.')
            prior=self.db.execute('SELECT value FROM feedback WHERE a=? AND b=?',(left,right)).fetchone()
            if prior and prior[0]==value: return
            self.db.execute('INSERT OR REPLACE INTO feedback VALUES(?,?,?)',(left,right,value))
            self.db.execute('INSERT INTO relationship_events(a,b,value,created) VALUES(?,?,?,?)',(left,right,value,time.time()))

    def graph(self):
        """Stream note bodies; bound generated suggestions and explicit edges."""
        notes=self.notes_summary()
        titles={}; metadata={n['id']:n for n in notes}
        for n in notes: titles.setdefault(n['title'].casefold(),[]).append(n['id'])
        count,total=self.db.execute('SELECT count(*),coalesce(sum(length(body)),0) FROM notes WHERE deleted=0').fetchone()
        suggestions_enabled=count<=300 and total<=MAX_GRAPH_TEXT
        vectors={}; edges={}; full=False
        for row in self.db.execute('SELECT id,body FROM notes WHERE deleted=0 ORDER BY updated DESC'):
            nid,body=row[0],row[1]
            if suggestions_enabled:
                meta=metadata[nid]
                vectors[nid]=self._note_vector({'id':nid,'title':meta['title'],'updated':meta['updated'],'body':body})
            if not full:
                for match in LINK.finditer(body):
                    for other in titles.get(match.group(1).strip().casefold(),[]):
                        if other!=nid: edges[(nid,other,'link')]=(nid,other,'link',1.0)
                        if len(edges)>=MAX_GRAPH_EDGES: full=True; break
                    if full: break
        if suggestions_enabled and not full:
            feedbacks={(r[0],r[1]):r[2] for r in self.db.execute('SELECT a,b,value FROM feedback')}
            for i,n in enumerate(notes):
                for other in notes[i+1:]:
                    pair=tuple(sorted((n['id'],other['id'])))
                    feedback=feedbacks.get(pair,0)
                    if feedback<0: continue
                    score=vector_similarity(vectors[n['id']],vectors[other['id']])
                    if feedback>0: score=min(1,score+0.25)
                    if score>=0.12: edges[(pair[0],pair[1],'suggestion')]=(pair[0],pair[1],'suggestion',score)
                    if len(edges)>=MAX_GRAPH_EDGES: full=True; break
                if full: break
        return notes,list(edges.values())

    def backlinks(self, note_id, limit=500):
        if type(limit) is not int or not 1<=limit<=500: raise ValueError('Backlink limit must be between 1 and 500.')
        note=self.get(note_id)
        if not note or note['deleted']: return []
        title=note['title'].casefold(); result=[]; self.db.row_factory=sqlite3.Row
        for n in self.db.execute('SELECT * FROM notes WHERE deleted=0 ORDER BY updated DESC'):
            if n['id']!=note_id and any(match.group(1).strip().casefold()==title for match in LINK.finditer(n['body'])):
                result.append(n)
                if len(result)>=limit: break
        return result

    def approved_relationships(self, note_id, limit=500):
        """Return a bounded set of active relationships explicitly approved by the user."""
        if type(limit) is not int or not 1<=limit<=500: raise ValueError('Relationship limit must be between 1 and 500.')
        self.db.row_factory=sqlite3.Row
        return self.db.execute("""SELECT n.* FROM feedback f JOIN notes n ON n.id=CASE WHEN f.a=? THEN f.b ELSE f.a END
                                  WHERE (f.a=? OR f.b=?) AND f.value=1 AND n.deleted=0 ORDER BY n.title,n.id LIMIT ?""",(note_id,note_id,note_id,limit)).fetchall()

    def observations(self):
        """Bounded heuristics for further investigation, never assertions of fact."""
        _,edges=self.graph()
        connected={x for a,b,_,_ in edges for x in (a,b)}
        out=[]
        for note_id,body in self.db.execute('SELECT id,body FROM notes WHERE deleted=0 ORDER BY updated DESC'):
            if note_id not in connected: out.append((note_id,'No connections found among evaluated links'))
            if len(words(body[:20_000]))<20: out.append((note_id,'Short note; consider elaborating'))
            for line in body.splitlines():
                if '?' in line and len(line.strip())<=300: out.append((note_id,'Question: '+line.strip()))
                if len(out)>=200: break
            if len(out)>=200: break
        return out[:200]

    def timeline_events(self, limit=200):
        """List recent revision metadata without loading full historical bodies."""
        if type(limit) is not int or not 1<=limit<=1000: raise ValueError('Timeline limit must be between 1 and 1000.')
        self.db.row_factory=sqlite3.Row
        return self.db.execute("""SELECT 'revision' AS kind,r.id,r.note_id,NULL AS other_id,r.title,r.created,NULL AS value
                                  FROM revisions r JOIN notes n ON n.id=r.note_id WHERE n.deleted=0
                                  UNION ALL
                                  SELECT 'relationship' AS kind,e.id,e.a AS note_id,e.b AS other_id,n.title,e.created,e.value
                                  FROM relationship_events e JOIN notes n ON n.id=e.a JOIN notes other ON other.id=e.b
                                  WHERE n.deleted=0 AND other.deleted=0
                                  ORDER BY 6 DESC,2 DESC LIMIT ?""",(limit,)).fetchall()

    def get_revision(self, revision_id):
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT r.* FROM revisions r JOIN notes n ON n.id=r.note_id WHERE r.id=? AND n.deleted=0',(revision_id,)).fetchone()

    def revisions(self, note_id):
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT * FROM revisions WHERE note_id=? ORDER BY id DESC',(note_id,)).fetchall()

    def restore_revision(self, revision_id):
        self.db.row_factory=sqlite3.Row
        r=self.db.execute('SELECT * FROM revisions WHERE id=?',(revision_id,)).fetchone()
        if not r: raise ValueError('Revision not found.')
        n=self.get(r['note_id'])
        if not n or n['deleted']: raise ValueError('Note not found.')
        self.save(r['title'],r['body'],r['folder'] if r['folder'] is not None else n['folder'],r['tags'] if r['tags'] is not None else n['tags'],n['id'],expected_updated=n['updated'])

    def integrity_check(self):
        """Check SQLite, referential integrity and the external-content FTS index."""
        result=self.db.execute('PRAGMA integrity_check').fetchall()
        if any(row[0]!='ok' for row in result): raise ValueError('SQLite integrity check failed.')
        if self.db.execute('PRAGMA foreign_key_check').fetchone(): raise ValueError('Vault has invalid references.')
        try:
            with self.db: self.db.execute("INSERT INTO notes_fts(notes_fts, rank) VALUES('integrity-check', 1)")
        except sqlite3.DatabaseError as error: raise ValueError('Search index integrity check failed; rebuild the search index.') from error
        return True

    def rebuild_search(self):
        """Rebuild the derived full-text index without modifying notes."""
        with self.db: self.db.execute("INSERT INTO notes_fts(notes_fts) VALUES('rebuild')")
        return self.integrity_check()

    def add_attachment(self, note_id, source):
        if not self.get(note_id): raise ValueError('Note not found.')
        path=Path(source)
        name=path.name
        if not name or len(name)>255 or '\\' in name or any(ord(c)<32 for c in name): raise ValueError('Invalid attachment name.')
        data=read_regular_file(path,10_000_000)
        with self.db:
            cur=self.db.execute('INSERT INTO attachments(note_id,name,data,created) VALUES(?,?,?,?)',(note_id,name,data,time.time()))
        return cur.lastrowid

    def attachments(self, note_id):
        self.db.row_factory=sqlite3.Row
        return self.db.execute('SELECT id,note_id,name,length(data) AS size,created FROM attachments WHERE note_id=? ORDER BY id',(note_id,)).fetchall()

    def export_attachment(self, attachment_id, target):
        row=self.db.execute('SELECT data FROM attachments WHERE id=?',(attachment_id,)).fetchone()
        if not row: raise ValueError('Attachment not found.')
        fd=os.open(os.fspath(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'wb') as out: out.write(row[0]); out.flush(); os.fsync(out.fileno())
        except BaseException:
            try: os.unlink(target)
            except OSError: pass
            raise

    def backup(self, target):
        target=Path(target)
        fd=os.open(os.fspath(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        os.close(fd)
        dest=None
        try:
            dest=sqlite3.connect(str(target))
            self.db.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('Backup failed integrity check.')
            dest.close(); dest=None
        except BaseException:
            if dest: dest.close()
            try: target.unlink()
            except FileNotFoundError: pass
            raise

    def _portable_bytes(self):
        self.db.row_factory=sqlite3.Row
        with self.db:
            self.db.execute('BEGIN')
            counts=[self.db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('notes','revisions','feedback','attachments','memory_signals','relationship_events')]
            if any(count>limit for count,limit in zip(counts,(10000,100000,100000,10000,10000,100000))):
                raise ValueError('Vault has too many items for a portable export; use SQLite backup instead.')
            # Reject large snapshots before copying all rows and attachment bytes into Python.
            note_bytes=self.db.execute('SELECT coalesce(sum(length(CAST(title AS BLOB))+length(CAST(body AS BLOB))+length(CAST(folder AS BLOB))+length(CAST(tags AS BLOB))),0) FROM notes').fetchone()[0]
            revision_bytes=self.db.execute('SELECT coalesce(sum(length(CAST(title AS BLOB))+length(CAST(body AS BLOB))+coalesce(length(CAST(folder AS BLOB)),0)+coalesce(length(CAST(tags AS BLOB)),0)),0) FROM revisions').fetchone()[0]
            attachment_bytes=self.db.execute('SELECT coalesce(sum((length(data)+2)/3*4+length(CAST(name AS BLOB))),0) FROM attachments').fetchone()[0]
            if note_bytes+revision_bytes+attachment_bytes>50_000_000:
                raise ValueError('Vault exceeds the portable export limit; use SQLite backup instead.')
            data={'format':'mnemosyne-v4', 'notes':[dict(r) for r in self.db.execute('SELECT * FROM notes ORDER BY id')],
                  'revisions':[dict(r) for r in self.db.execute('SELECT * FROM revisions ORDER BY id')],
                  'feedback':[dict(r) for r in self.db.execute('SELECT * FROM feedback ORDER BY a,b')],
                  'memory_signals':[dict(r) for r in self.db.execute('SELECT * FROM memory_signals ORDER BY note_id')],
                  'relationship_events':[dict(r) for r in self.db.execute('SELECT * FROM relationship_events ORDER BY id')],
                  'attachments':[{'id':r['id'],'note_id':r['note_id'],'name':r['name'],'data':base64.b64encode(r['data']).decode('ascii'),'created':r['created']} for r in self.db.execute('SELECT * FROM attachments ORDER BY id')]}
        encoded=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
        if len(encoded)>50_000_000: raise ValueError('Vault exceeds the 50 MB portable export limit; use SQLite backup instead.')
        return encoded

    def export_portable(self, target):
        """Export active and trashed notes, revisions and feedback as plaintext JSON."""
        encoded=self._portable_bytes()
        # Exclusive creation protects existing files and avoids following an existing symlink.
        fd=os.open(os.fspath(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'wb') as out:
                out.write(encoded)
                out.flush(); os.fsync(out.fileno())
        except BaseException:
            try: os.unlink(target)
            except OSError: pass
            raise

    @classmethod
    def import_portable(cls, source, target):
        """Create a new vault from a bounded, validated export; never overwrite."""
        raw=read_regular_file(source,50_000_000)
        return cls._import_portable_bytes(raw,target)

    def encrypted_backup(self, target, password):
        """Encrypt a consistent portable snapshot without writing plaintext snapshots."""
        import encrypted_backup
        encrypted=encrypted_backup.encrypt(self._portable_bytes(),password)
        fd=os.open(os.fspath(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'wb') as out:
                out.write(encrypted); out.flush(); os.fsync(out.fileno())
        except BaseException:
            try: os.unlink(target)
            except OSError: pass
            raise

    @classmethod
    def restore_encrypted_backup(cls, source, target, password):
        """Authenticate before creating a new, explicitly plaintext SQLite vault."""
        import encrypted_backup
        limit=encrypted_backup.MAX_DATABASE+len(encrypted_backup.MAGIC)+encrypted_backup.SALT_BYTES+encrypted_backup.NONCE_BYTES+encrypted_backup.MAC_BYTES
        encrypted=read_regular_file(source,limit)
        raw=encrypted_backup.decrypt(encrypted,password)
        return cls._import_portable_bytes(raw,target)

    @classmethod
    def _import_portable_bytes(cls, raw, target, *, memory=False):
        try: data=json.loads(raw)
        except (ValueError,UnicodeError,RecursionError) as e: raise ValueError('Invalid export file.') from e
        if not isinstance(data,dict) or data.get('format') not in ('mnemosyne-v1','mnemosyne-v2','mnemosyne-v3','mnemosyne-v4'): raise ValueError('Unsupported export format.')
        notes=data.get('notes'); revs=data.get('revisions'); feedback=data.get('feedback'); attachments=data.get('attachments',[]) if data['format'] in ('mnemosyne-v2','mnemosyne-v3','mnemosyne-v4') else []; memory_items=data.get('memory_signals',[]) if data['format'] in ('mnemosyne-v3','mnemosyne-v4') else []; event_items=data.get('relationship_events',[]) if data['format']=='mnemosyne-v4' else []
        if not all(isinstance(x,list) for x in (notes,revs,feedback,attachments,memory_items,event_items)) or len(notes)>10000 or len(revs)>100000 or len(feedback)>100000 or len(attachments)>10000 or len(memory_items)>10000 or len(event_items)>100000: raise ValueError('Invalid export contents or excessive item count.')
        def validid(x): return type(x) is int and 0<x<2**63
        def validtime(x): return type(x) in (int,float) and math.isfinite(x) and 0<=x<1e12
        ids=set()
        for n in notes:
            if not isinstance(n,dict) or not validid(n.get('id')) or n['id'] in ids or not isinstance(n.get('title'),str) or not n['title'].strip() or len(n['title'])>200 or not isinstance(n.get('body'),str) or len(n['body'])>MAX_TEXT or not isinstance(n.get('folder'),str) or len(n['folder'])>500 or not isinstance(n.get('tags'),str) or len(n['tags'])>1000 or not validtime(n.get('updated')) or type(n.get('deleted')) is not int or n['deleted'] not in (0,1): raise ValueError('Invalid note in export.')
            ids.add(n['id'])
        rids=set()
        for r in revs:
            if not isinstance(r,dict) or not validid(r.get('id')) or r['id'] in rids or not validid(r.get('note_id')) or r['note_id'] not in ids or not isinstance(r.get('title'),str) or not r['title'].strip() or len(r['title'])>200 or not isinstance(r.get('body'),str) or len(r['body'])>MAX_TEXT or not validtime(r.get('created')): raise ValueError('Invalid revision in export.')
            for field,limit in (('folder',500),('tags',1000)):
                value=r.get(field)
                if value is not None and (not isinstance(value,str) or len(value)>limit): raise ValueError('Invalid revision metadata.')
                r[field]=value
            rids.add(r['id'])
        pairs=set()
        for f in feedback:
            if not isinstance(f,dict) or not validid(f.get('a')) or not validid(f.get('b')) or f['a'] not in ids or f['b'] not in ids or f['a']>=f['b'] or type(f.get('value')) is not int or f['value'] not in (-1,1) or (f['a'],f['b']) in pairs: raise ValueError('Invalid feedback in export.')
            pairs.add((f['a'],f['b']))
        memory_ids=set()
        for item in memory_items:
            if not isinstance(item,dict) or not validid(item.get('note_id')) or item['note_id'] not in ids or item['note_id'] in memory_ids or type(item.get('accesses')) is not int or not 0<=item['accesses']<=1000000000 or not validtime(item.get('last_accessed')) or type(item.get('importance')) is not int or not 0<=item['importance']<=5: raise ValueError('Invalid memory signals in export.')
            memory_ids.add(item['note_id'])
        event_ids=set()
        for event in event_items:
            if not isinstance(event,dict) or not validid(event.get('id')) or event['id'] in event_ids or not validid(event.get('a')) or not validid(event.get('b')) or event['a'] not in ids or event['b'] not in ids or event['a']>=event['b'] or type(event.get('value')) is not int or event['value'] not in (-1,1) or not validtime(event.get('created')): raise ValueError('Invalid relationship event in export.')
            event_ids.add(event['id'])
        aids=set()
        for attachment in attachments:
            if not isinstance(attachment,dict) or not validid(attachment.get('id')) or attachment['id'] in aids or not validid(attachment.get('note_id')) or attachment['note_id'] not in ids or not isinstance(attachment.get('name'),str) or not attachment['name'] or len(attachment['name'])>255 or any(ord(c)<32 for c in attachment['name']) or '/' in attachment['name'] or '\\' in attachment['name'] or not isinstance(attachment.get('data'),str) or len(attachment['data'])>13_333_336 or not validtime(attachment.get('created')): raise ValueError('Invalid attachment in export.')
            try: attachment['data']=base64.b64decode(attachment['data'],validate=True)
            except (ValueError,binascii.Error): raise ValueError('Invalid attachment encoding.') from None
            if len(attachment['data'])>10_000_000: raise ValueError('Attachment exceeds size limit.')
            aids.add(attachment['id'])
        if not memory:
            fd=os.open(os.fspath(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
        vault=None
        try:
            vault=cls(None if memory else target)
            with vault.db:
                vault.db.executemany('INSERT INTO notes(id,title,body,folder,tags,updated,deleted) VALUES(:id,:title,:body,:folder,:tags,:updated,:deleted)',notes)
                vault.db.executemany('INSERT INTO revisions(id,note_id,title,body,created,folder,tags) VALUES(:id,:note_id,:title,:body,:created,:folder,:tags)',revs)
                vault.db.executemany('INSERT INTO feedback(a,b,value) VALUES(:a,:b,:value)',feedback)
                vault.db.executemany('INSERT INTO memory_signals(note_id,accesses,last_accessed,importance) VALUES(:note_id,:accesses,:last_accessed,:importance)',memory_items)
                vault.db.executemany('INSERT INTO relationship_events(id,a,b,value,created) VALUES(:id,:a,:b,:value,:created)',event_items)
                vault.db.executemany('INSERT INTO attachments(id,note_id,name,data,created) VALUES(:id,:note_id,:name,:data,:created)',attachments)
            if vault.db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('Restored database failed integrity check.')
            if memory: return vault
            vault.close(); vault=None
        except BaseException:
            if vault: vault.close()
            if not memory:
                for suffix in ('','-wal','-shm'):
                    try: os.unlink(os.fspath(target)+suffix)
                    except FileNotFoundError: pass
            raise

    def close(self):
        self._vector_cache.clear(); self._vector_cache_size=0
        self.db.close()
