"""Disk-backed DDS directory. A hit reads only the selected member from its BSA."""
from pathlib import Path
from contextlib import closing
from .index import sqlite3
from dds_archive import BsaArchive, BsaIndex, BsaMember
from dds_sources import DdsSourceProvider, GAME_DATA_OWNER


class Directory:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        CREATE TABLE IF NOT EXISTS archives(id INTEGER PRIMARY KEY, path TEXT UNIQUE,
            size INTEGER, modified INTEGER, version INTEGER, flags INTEGER);
        CREATE TABLE IF NOT EXISTS members(archive INTEGER, name TEXT, offset INTEGER,
            size INTEGER, packed INTEGER, PRIMARY KEY(archive,name)) WITHOUT ROWID;
        """)
        self.active = []
        self.errors = []

    def prepare(self, packs, stop, progress):
        self.active = []
        self.errors = []
        for owner, filename in packs:
            if stop():
                raise InterruptedError()
            try:
                path = Path(filename)
                stat = path.stat()
                hit = self.db.execute('SELECT id,version,flags FROM archives WHERE path=? AND size=? AND modified=?',
                    (filename,stat.st_size,stat.st_mtime_ns)).fetchone()
                if hit is None:
                    progress('Reading '+path.name)
                    with closing(BsaArchive(path)) as archive, self.db:
                        idx = archive.index
                        self.db.execute('DELETE FROM members WHERE archive=(SELECT id FROM archives WHERE path=?)',(filename,))
                        fid = self.db.execute('INSERT OR REPLACE INTO archives(path,size,modified,version,flags) VALUES(?,?,?,?,?)',
                            (filename,stat.st_size,stat.st_mtime_ns,idx.version,idx.archive_flags)).lastrowid
                        self.db.executemany('INSERT OR REPLACE INTO members VALUES(?,?,?,?,?)',
                            ((fid,m.virtual_path,m.offset,m.stored_size,m.compressed)
                             for m in idx.members if m.virtual_path.endswith('.dds')))
                        hit = (fid,idx.version,idx.archive_flags)
                self.active.append((owner,path,*hit))
            except Exception as exc:
                self.errors.append(f'{filename}: {exc}')

    def find(self, key):
        for owner,path,fid,version,flags in reversed(self.active):
            row = self.db.execute('SELECT offset,size,packed FROM members WHERE archive=? AND name=?',(fid,key)).fetchone()
            if row:
                with closing(BsaArchive(path)) as archive:
                    archive._index = BsaIndex(path,version,flags,())
                    data = archive.extract(BsaMember(key,*row))
                yield DdsSourceProvider(f'{owner} - {path.name}',key,'bsa',owner,
                    archive_path=str(path),archive_name=path.name,data=data,is_game=owner==GAME_DATA_OWNER)

    def close(self):
        self.db.close()

