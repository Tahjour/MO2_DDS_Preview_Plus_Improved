"""Snapshot MO2 state on the GUI thread. Only plain paths reach worker threads."""
import os
import queue
import time
from pathlib import Path
from PyQt6.QtCore import QThread, pyqtSignal, QStandardPaths
from PyQt6.QtWidgets import QApplication
from dds_sources import _feature_archive_names, _game_data_path, GAME_DATA_OWNER


def snapshot(org):
    import mobase
    mods = org.modList()
    roots = []
    game = _game_data_path(org)
    if game:
        roots.append((GAME_DATA_OWNER,str(game)))
    enabled = []
    for name in mods.allModsByProfilePriority():
        if mods.state(name) & mobase.ModState.ACTIVE:
            mod = mods.getMod(name)
            if mod and not name.lower().endswith('_separator'):
                priority = mods.priority(name) if hasattr(mods,'priority') else len(enabled)
                enabled.append((priority,name,str(mod.absolutePath())))
    roots.extend((n,p) for _,n,p in sorted(enabled))
    if hasattr(org,'overwritePath'):
        roots.append(('Overwrite',str(org.overwritePath())))
    plugins = org.pluginList()
    active = sorted((plugins.loadOrder(s),s) for s in plugins.pluginNames()
                    if plugins.state(s) == mobase.PluginState.ACTIVE)
    ini = _feature_archive_names(org)
    return tuple(roots),tuple(ini),tuple(n for _,n in active)


class SharedIndex(QThread):
    progress = pyqtSignal(str)
    results = pyqtSignal(str,object,str)
    sources = pyqtSignal(int,object,str)

    def __init__(self, org, path):
        super().__init__()
        self.org = org
        self.path = path
        self.jobs = queue.Queue()
        self.serial = 0
        self.hidden_roots = {}
        self.current = None
        self.message = 'Preparing mesh index…'
        self.progress.connect(self.remember)
        for obj, names in ((org,('onProfileChanged',)),
                           (org.modList(),('onModInstalled','onModRemoved','onModStateChanged','onModMoved')),
                           (org.pluginList(),('onPluginMoved','onPluginStateChanged'))):
            for name in names:
                try:
                    getattr(obj,name)(self.statesChanged if name=='onModStateChanged' else self.invalidate)
                except (AttributeError,TypeError,RuntimeError):
                    pass
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        self.start(QThread.Priority.LowPriority)

    def remember(self, msg):
        self.message = msg

    def statesChanged(self, changes):
        self.invalidate()

    def invalidate(self, *_):
        self.current = None

    def request(self, key, initial=None, force=False):
        self.serial += 1
        if force or self.current is None:
            self.current = snapshot(self.org)
            force = True
        self.jobs.put((self.serial,self.current,key,initial,force))
        return self.serial

    def shutdown(self):
        self.requestInterruption()
        self.jobs.put(None)
        self.wait()

    def run(self):
        try:
            from .index import Catalog, archives
            from .toc import Directory
            directory = Directory(self.path+'.archives')
        except Exception as exc:
            self.progress.emit(f'Cannot start DDS index: {exc}')
            print('DDS index unavailable:',exc)
            return
        state = None
        catalog = None
        pending = set()
        dirty = True
        try:
            while not self.isInterruptionRequested():
                job = self.jobs.get()
                if job is None:
                    return
                serial, spec, key, initial, force = job
                try:
                    if spec != state or force:
                        packs = archives(*spec)
                        directory.prepare(packs,self.isInterruptionRequested,self.progress.emit)
                        texture_roots = [(n,r) for n,r in spec[0] if n not in (GAME_DATA_OWNER,'Overwrite')
                                         and os.path.isdir(os.path.join(r,'textures'))]
                        state = spec
                        dirty = True
                    def answer(job):
                        token, _, target, providers, _ = job
                        if providers is not None:
                            self.hidden_roots[target] = [(n,r) for n,r in texture_roots if os.path.isfile(os.path.join(r,target+'.mohidden'))]
                            found = list(providers)
                            found.extend(directory.find(target))
                            self.sources.emit(token,found,'')
                        if target:
                            pending.add(target)

                    postpone = False
                    next_update = time.monotonic()+1
                    partial = {}

                    def interrupt():
                        nonlocal postpone,next_update
                        if pending and time.monotonic() >= next_update:
                            next_update = time.monotonic()+3
                            for target in pending:
                                rows = catalog.lookup(target)
                                if rows and rows != partial.get(target):
                                    partial[target] = rows
                                    self.results.emit(target,rows,'Scanning…')
                        if self.isInterruptionRequested():
                            return True
                        while not postpone and not self.jobs.empty():
                            extra = self.jobs.get_nowait()
                            if extra is None:
                                return True
                            if extra[1] is not state or extra[-1]:
                                postpone = True
                                self.jobs.put(extra)
                                break
                            try:
                                answer(extra)
                            except Exception as exc:
                                self.sources.emit(extra[0],[],str(exc))
                        return False

                    answer(job)
                    if not self.jobs.empty():
                        continue
                    if catalog is None:
                        catalog = Catalog(self.path)
                    if dirty:
                        catalog.update(spec[0],packs,self.progress.emit,interrupt)
                        dirty = False
                        print(f'DDS index: {catalog.count} sources, {catalog.reads} meshes read, errors {catalog.errors[:3]}')
                    for target in pending:
                        errors = len(catalog.errors)+len(directory.errors)
                        info = f'Incomplete · {errors} errors' if errors else ''
                        self.results.emit(target,catalog.lookup(target),info)
                    pending.clear()
                    self.progress.emit('')
                except InterruptedError:
                    return
                except Exception as exc:
                    msg = f'Index error: {exc}'
                    self.progress.emit(msg)
                    self.sources.emit(serial,[],msg)
                    print(msg)
        finally:
            directory.close()
            if catalog:
                catalog.close()


def service(org):
    app = QApplication.instance()
    if not hasattr(app,'dds_plus_index'):
        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericCacheLocation)) / 'MO2-DDS-Plus'
        base.mkdir(parents=True,exist_ok=True)
        app.dds_plus_index = SharedIndex(org,str(base/'references-v1.sqlite'))
    return app.dds_plus_index

