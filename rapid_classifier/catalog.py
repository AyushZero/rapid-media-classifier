"""Transactional catalog. Tags and paths never modify the source media."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import sqlite3
import uuid
from .model import Item,PHOTOS,VIDEOS

class Catalog:
    def __init__(self,path):
        self.path=str(Path(path).resolve())
        Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS media (
                    id TEXT PRIMARY KEY, path TEXT NOT NULL, path_key TEXT UNIQUE NOT NULL,
                    kind TEXT NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0,
                    width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
                    duration REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS tags (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL,
                    parent_id TEXT REFERENCES tags(id));
                CREATE TABLE IF NOT EXISTS media_tags (
                    media_id TEXT REFERENCES media(id) ON DELETE CASCADE,
                    tag_id TEXT REFERENCES tags(id) ON DELETE CASCADE,
                    PRIMARY KEY(media_id,tag_id));
                CREATE INDEX IF NOT EXISTS tag_media ON media_tags(tag_id,media_id);
                CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS graph_positions (id TEXT PRIMARY KEY,x REAL,y REAL);
                PRAGMA user_version=1;
            ''')

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db: yield db
        finally: db.close()

    def import_paths(self,paths):
        added=0
        with self.connect() as db:
            for filename in paths:
                path=Path(filename)
                if not path.is_file() or path.suffix.lower() not in PHOTOS|VIDEOS: continue
                absolute=str(path.resolve())
                result=db.execute('INSERT OR IGNORE INTO media(id,path,path_key,kind) VALUES(?,?,?,?)',
                    (uuid.uuid4().hex,absolute,os.path.normcase(absolute),'photo' if path.suffix.lower() in PHOTOS else 'video'))
                added+=result.rowcount
        return added

    def all_media(self):
        with self.connect() as db: return [dict(r) for r in db.execute('SELECT * FROM media ORDER BY rowid')]

    def item(self,media_id):
        with self.connect() as db:
            row=db.execute('SELECT * FROM media WHERE id=?',(media_id,)).fetchone()
        if row is None: raise KeyError(media_id)
        return Item(path=row['path'],kind=row['kind'],id=row['id'],width=row['width'],height=row['height'],
                    duration=row['duration'],reviewed=bool(row['reviewed']),error=row['error'],mode='fit')

    def metadata(self,media_id,width,height,duration,error=''):
        with self.connect() as db:
            db.execute('UPDATE media SET width=?,height=?,duration=?,error=? WHERE id=?',(width,height,duration,error,media_id))

    def tags(self):
        with self.connect() as db: return [dict(r) for r in db.execute('SELECT * FROM tags ORDER BY normalized,id')]

    def create_tag(self,name,parent_id=None):
        name=name.strip()
        if not name: raise ValueError('Tag name cannot be empty')
        if '/' in name: raise ValueError('Use the Parent selector for hierarchy, rather than / in a tag name')
        with self.connect() as db:
            row=db.execute('SELECT id FROM tags WHERE normalized=? AND parent_id IS ?', (name.casefold(),parent_id)).fetchone()
            if row: return row['id']
            identity=uuid.uuid4().hex
            db.execute('INSERT INTO tags VALUES(?,?,?,?)',(identity,name,name.casefold(),parent_id))
        return identity

    def assigned(self,media_id):
        with self.connect() as db:
            return [r[0] for r in db.execute('SELECT tag_id FROM media_tags WHERE media_id=?',(media_id,))]

    def assign(self,media_id,tag_ids,reviewed=None):
        with self.connect() as db:
            db.execute('DELETE FROM media_tags WHERE media_id=?',(media_id,))
            db.executemany('INSERT INTO media_tags VALUES(?,?)',[(media_id,t) for t in set(tag_ids)])
            if reviewed is not None: db.execute('UPDATE media SET reviewed=? WHERE id=?',(int(reviewed),media_id))

    def tag_paths(self):
        tags={t['id']:t for t in self.tags()}
        result={}
        for identity in tags:
            chain=[]; current=identity; seen=set()
            while current and current in tags and current not in seen:
                seen.add(current); chain.append(tags[current]['name']); current=tags[current]['parent_id']
            result[identity]=' / '.join(reversed(chain))
        return result

    def descendants(self,tag_id):
        with self.connect() as db:
            return {row[0] for row in db.execute('''WITH RECURSIVE tree(id) AS (
                SELECT id FROM tags WHERE id=? UNION SELECT tags.id FROM tags JOIN tree ON tags.parent_id=tree.id)
                SELECT id FROM tree''',(tag_id,))}

    def edit_tag(self,identity,name,parent_id=None):
        name=name.strip()
        if not name or '/' in name: raise ValueError('Use a non-empty tag name without /')
        if parent_id in self.descendants(identity): raise ValueError('A tag cannot be its own ancestor')
        with self.connect() as db:
            duplicate=db.execute('SELECT id FROM tags WHERE normalized=? AND parent_id IS ? AND id<>?',(name.casefold(),parent_id,identity)).fetchone()
            if duplicate: raise ValueError('That tag already exists under this parent')
            db.execute('UPDATE tags SET name=?,normalized=?,parent_id=? WHERE id=?',(name,name.casefold(),parent_id,identity))

    def query(self,tags=(),mode='Any',kind='All',review='All',untagged=False,search=''):
        clauses=[]; args=[]
        if tags:
            groups=[]
            for tag in tags:
                ids=sorted(self.descendants(tag))
                if not ids: groups.append('0'); continue
                groups.append('EXISTS (SELECT 1 FROM media_tags mt WHERE mt.media_id=m.id AND mt.tag_id IN ('+','.join('?' for _ in ids)+'))')
                args.extend(ids)
            clauses.append('('+(' AND ' if mode=='All' else ' OR ').join(groups)+')')
        if kind in ('photo','video'): clauses.append('m.kind=?'); args.append(kind)
        if review in ('Reviewed','Unreviewed'): clauses.append('m.reviewed=?'); args.append(int(review=='Reviewed'))
        if untagged: clauses.append('NOT EXISTS (SELECT 1 FROM media_tags mt WHERE mt.media_id=m.id)')
        if search:
            clauses.append('m.path LIKE ? ESCAPE "\\"'); args.append('%'+search.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%')
        with self.connect() as db:
            sql='SELECT m.* FROM media m'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY m.rowid'
            return [dict(row) for row in db.execute(sql,args)]

    def preference(self,key,default=None):
        with self.connect() as db:
            row=db.execute('SELECT value FROM preferences WHERE key=?',(key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_preference(self,key,value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO preferences VALUES(?,?)',(key,json.dumps(value)))
