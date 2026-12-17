"""Reverse DDS lookup. Worker-only filesystem and SQLite operations, no Qt or MO2 calls."""
import os
import re
try:
    import sqlite3
except ImportError:
    import ctypes
    _sqlite = ctypes.WinDLL(os.path.join(os.path.dirname(__file__), 'sqlite3.dll'))
    import sqlite3
import struct
from pathlib import Path
from contextlib import closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from dds_archive import BsaArchive, normalize_virtual_path as norm

# Bethesda shader texture sets contain length-prefixed strings. Match complete paths
# (including paths relative to textures/) and never match on the basename alone.
_root = re.compile(rb'textures[\\/]', re.I)


def offsets(data):
    # bytes.find scans large binary geometry without per-byte regex overhead.
    block = data.lower()
    start = 0
    while (pos := block.find(b'.dds',start)) >= 0:
        start = pos + 4
        yield start


def references(data):
    found = set()
    for end in offsets(data):
        start = max(0, end - 1024)
        chunk = data[start:end]
        # NIF strings are uint32 length followed by the bytes, without terminator.
        pos = chunk.rfind(b'\0', 0, -4) + 1
        if pos >= 4 and struct.unpack_from('<I', chunk, pos-4)[0] in (len(chunk)-pos, len(chunk)-pos+1):
            raw = chunk[pos:]
        else:
            prefix = _root.search(chunk, pos)
            if not prefix:
                continue
            raw = chunk[prefix.start():]
        if any(c < 32 or c in b'<>:"|?*' for c in raw):
            continue
        value = norm(raw.decode('utf-8', 'replace').replace('\\\\','\\'))
        value = value.removeprefix('data/')
        if '..' not in value.split('/'):
            found.add(value if value.startswith('textures/') else 'textures/'+value)
    return found


def archives(roots, ini, plugins):
    # A higher priority copy of an archive shadows the entire lower archive.
    visible = {}
    for owner, root in roots:
        try:
            with os.scandir(root) as files:
                for f in files:
                    if f.name.lower().endswith('.bsa') and f.is_file():
                        visible[f.name.lower()] = (owner, f.path)
        except (FileNotFoundError, NotADirectoryError):
            continue
    order = dict.fromkeys(Path(s).name.lower() for s in ini)
    for plugin in plugins:
        for suffix in ('.bsa',' - textures.bsa'):
            order.setdefault(Path(plugin).stem.lower()+suffix)
    return [visible[name] for name in order if name in visible]


def walk_meshes(root):
    pending = [os.path.join(root, 'meshes')]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for f in entries:
                    if f.is_dir(follow_symlinks=False) and not os.path.isjunction(f.path):
                        pending.append(f.path)
                    elif f.name.lower().endswith(('.nif', '.nif.mohidden')) and f.is_file():
                        yield f
        except (FileNotFoundError, NotADirectoryError):
            continue




@contextmanager
def closing_transaction(db):
    # Batch loose writes. Keep each archive atomic if interrupted.
    db.execute("SAVEPOINT source")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO source")
        raise
    finally:
        db.execute("RELEASE source")


class Catalog:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA cache_size=-65536;
        PRAGMA temp_store=MEMORY;
        CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT UNIQUE, stamp TEXT);
        CREATE TABLE IF NOT EXISTS meshes(id INTEGER PRIMARY KEY, file INTEGER, name TEXT);
        CREATE INDEX IF NOT EXISTS by_file ON meshes(file);
        CREATE INDEX IF NOT EXISTS by_name ON meshes(name);
        CREATE TABLE IF NOT EXISTS refs(dds TEXT, mesh INTEGER);
        CREATE INDEX IF NOT EXISTS by_dds ON refs(dds);
        CREATE INDEX IF NOT EXISTS by_mesh ON refs(mesh);
        CREATE TEMP TABLE active(file INTEGER PRIMARY KEY, owner TEXT, rank INTEGER, packed INTEGER, hidden INTEGER);
        """)

    def close(self):
        self.db.close()

    def update(self, roots, packs, progress, stop):
        db = self.db
        db.execute('DELETE FROM active')
        old = {p:(i,s) for i,p,s in db.execute('SELECT * FROM files')}
        self.errors = []
        self.reads = 0
        self.count = 0

        def record(fid, name, paths):
            key = db.execute('INSERT INTO meshes(file,name) VALUES(?,?)',(fid,name)).lastrowid
            db.executemany('INSERT INTO refs VALUES(?,?)', ((dds,key) for dds in paths))
            self.reads += 1
            if self.reads % 2000 == 0:
                progress(f'{self.reads:,} meshes read…')

        def visit(path, owner, rank, packed, name, stat, future=None):
            stamp = f'{stat.st_mtime_ns}:{stat.st_size}'
            fid, prior = old.get(path, (None,None))
            if stamp != prior:
                if self.count % 512 == 0:
                    db.commit()
                if not db.in_transaction:
                    db.execute('BEGIN')
                with closing_transaction(db):
                    if fid is None:
                        fid = db.execute('INSERT INTO files(path,stamp) VALUES(?,?)',(path,stamp)).lastrowid
                    else:
                        db.execute('DELETE FROM refs WHERE mesh IN (SELECT id FROM meshes WHERE file=?)',(fid,))
                        db.execute('DELETE FROM meshes WHERE file=?',(fid,))
                        db.execute('UPDATE files SET stamp=? WHERE id=?',(stamp,fid))
                    if packed:
                        with closing(BsaArchive(Path(path))) as archive:
                            for member in archive.members:
                                if stop():
                                    raise InterruptedError()
                                if member.virtual_path.endswith('.nif'):
                                    try:
                                        record(fid, member.virtual_path, references(archive.extract(member)))
                                    except (OSError, ValueError, RuntimeError) as exc:
                                        self.errors.append(str(exc))
                                        db.execute("UPDATE files SET stamp='' WHERE id=?",(fid,))
                    else:
                        record(fid, name, future.result())
            db.execute('INSERT OR REPLACE INTO active VALUES(?,?,?,?,?)',
                       (fid,owner,rank,packed,path.lower().endswith('.mohidden')))
            self.count += 1

        for i,(owner,path) in reversed(list(enumerate(packs))):
            if stop():
                raise InterruptedError()
            progress('Checking ' + os.path.basename(path))
            try:
                visit(path,owner,i,True,None,os.stat(path))
            except InterruptedError:
                raise
            except Exception as exc:
                self.errors.append(f'{path}: {exc}')
            if i % 16 == 0:
                db.commit()
        def read_one(path):
            return references(Path(path).read_bytes())

        waiting = deque()
        def consume():
            if stop():
                raise InterruptedError()
            try:
                visit(*waiting.popleft())
            except OSError as exc:
                self.errors.append(str(exc))

        # A bounded read-ahead queue overlaps disk latency. Only the scan thread
        # uses SQLite. Futures return small path sets, never the mesh payloads.
        with ThreadPoolExecutor(max_workers=4,thread_name_prefix='DDS-NIF') as pool:
            for i,(owner,root) in reversed(list(enumerate(roots,len(packs)))):
                if stop():
                    raise InterruptedError()
                if i % 50 == 0:
                    progress(f'Checking meshes · {self.count:,} files')
                try:
                    for f in walk_meshes(root):
                        name = norm(os.path.relpath(f.path,root)).removesuffix('.mohidden')
                        stat = f.stat()
                        prior = old.get(f.path, (None,None))[1]
                        changed = prior != f'{stat.st_mtime_ns}:{stat.st_size}'
                        future = pool.submit(read_one,f.path) if changed else None
                        waiting.append((f.path,owner,i,False,name,stat,future))
                        if len(waiting) >= 32:
                            consume()
                except InterruptedError:
                    raise
                except OSError as exc:
                    self.errors.append(str(exc))
            while waiting:
                consume()
        db.commit()

    def lookup(self, dds):
        # Compare against ALL copies, even when the winner has no matching reference.
        return self.db.execute("""
        SELECT m.name, a.owner, f.path, a.packed, a.hidden,
          (a.hidden=0 AND NOT EXISTS (
            SELECT 1 FROM meshes other JOIN active o ON other.file=o.file
            WHERE other.name=m.name AND o.hidden=0 AND o.rank>a.rank))
        FROM refs r JOIN meshes m ON m.id=r.mesh JOIN active a ON m.file=a.file
        JOIN files f ON f.id=a.file WHERE r.dds=?
        ORDER BY m.name,a.hidden,a.rank DESC
        """,(norm(dds),)).fetchall()

