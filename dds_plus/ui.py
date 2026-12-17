import ctypes
import os
from pathlib import Path
from contextlib import closing
from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer, QPluginLoader, QProcess, QSize
from PyQt6.QtWidgets import (QApplication, QWidget, QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget,
                             QTreeWidgetItem, QComboBox, QLabel, QPushButton, QMessageBox, QHeaderView)
from dds_archive import BsaArchive, normalize_virtual_path as norm
from dds_sources import GAME_DATA_OWNER

BASE = Path(__file__).resolve().parent
_bridge = None
_loader = None


def button(layout, title, fn):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.clicked.connect(fn)
    layout.addWidget(b)
    return b


def explore(path):
    if path and os.path.isfile(path):
        QProcess.startDetached('explorer.exe',['/select,',os.path.normpath(path)])


def rename(parent, org, copies, restore):
    changes = []
    for owner, path in copies:
        mod = org.modList().getMod(owner)
        if not mod or owner in (GAME_DATA_OWNER,'Overwrite'):
            continue
        root = Path(mod.absolutePath()).resolve()
        src = Path(path)
        if (not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(root)
                or not str(src).lower().removesuffix('.mohidden').endswith(('.dds','.nif'))):
            continue
        if restore != str(src).lower().endswith('.mohidden'):
            continue
        dest = src.with_suffix('') if restore else Path(str(src)+'.mohidden')
        changes.append((src,dest))
    if not changes:
        QMessageBox.information(parent,'File copies','No eligible loose mod files.')
        return False
    title = 'Unhide' if restore else 'Hide Other Copies'
    if QMessageBox.question(parent,title,'Rename these loose files?\n\n'+'\n'.join(str(s) for s,d in changes),
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return False
    done = []
    try:
        for src,dest in changes:
            if dest.exists():
                raise FileExistsError(str(dest))
            src.rename(dest)
            done.append((src,dest))
    except OSError as exc:
        errors = [str(exc)]
        for src,dest in reversed(done):
            try:
                dest.rename(src)
            except OSError as err:
                errors.append(str(err))
        QMessageBox.warning(parent,title,'\n'.join(errors))
        return True
    try:
        org.refresh()
    except (AttributeError, RuntimeError):
        pass
    return True


def native_widget(org, mesh):
    global _bridge, _loader
    name, owner, path, packed, hidden, winner = mesh
    data = None
    if packed:
        with closing(BsaArchive(Path(path))) as archive:
            member = archive.find_member(name)
            if not member:
                raise ValueError('The mesh is no longer in the archive. Refresh the list.')
            data = archive.extract(member)
    app = QApplication.instance()
    handler = getattr(app,'ump_preview_file_handlers',{}).get('nif')
    if handler is not None and handler.name() == 'Preview NIF':
        return (handler.genDataPreview(data,name,QSize(1400,900)) if packed else
                handler.genFilePreview(path,QSize(1400,900)))
    dll = BASE.parent/'preview_nif.dll'
    loaded = ctypes.windll.kernel32.GetModuleHandleW
    loaded.argtypes = [ctypes.c_wchar_p]
    loaded.restype = ctypes.c_void_p
    if not org.isPluginEnabled('Preview NIF') or not loaded(str(dll)):
        raise RuntimeError('Enable Preview NIF in MO2 and restart it.')
    if _loader is None:
        _loader = QPluginLoader(str(dll))
    instance = _loader.instance()
    if instance is None or not instance.inherits('PreviewNif'):
        raise RuntimeError('Unable to access the loaded Preview NIF instance.')
    if _bridge is None:
        bridge = ctypes.CDLL(str(BASE/'nif_bridge.dll'))
        bridge.previewMesh.argtypes = [ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_char_p,ctypes.c_int]
        bridge.previewMesh.restype = ctypes.c_void_p
        _bridge = bridge
    address = _bridge.previewMesh(sip.unwrapinstance(instance),name if packed else path,data,len(data or b''))
    if not address:
        raise RuntimeError('Preview NIF could not load this mesh.')
    return sip.wrapinstance(address,QWidget)


class MeshWindow(QDialog):
    def __init__(self, parent, view, mesh, provider):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('NIF Preview  ·  ' + mesh[0])
        self.resize(1360,880)
        self.provider = provider
        self.view = view
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.status = QLabel()
        row.addWidget(self.status,1)
        button(row,'Selected DDS',lambda: self.choose(False))
        button(row,'Winning DDS',lambda: self.choose(True))
        layout.addWidget(view,1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.apply)
        self.choose(False)

    def choose(self, winner):
        self.winner = winner
        self.remaining = 100
        self.status.setText('Looking for '+self.provider.virtual_path)
        self.timer.start(100)

    def apply(self):
        self.remaining -= 1
        target = self.provider.archive_path or self.provider.physical_path
        for tree in self.view.findChildren(QTreeWidget):
            if tree.columnCount()<3 or not tree.isVisible():
                continue
            for i in range(tree.topLevelItemCount()):
                item = tree.topLevelItem(i)
                if norm(item.text(0)) != norm(self.provider.virtual_path):
                    continue
                box = tree.itemWidget(item,2)
                if isinstance(box,QComboBox):
                    index = 0 if self.winner else next((j for j in range(box.count())
                        if norm(str(box.itemData(j,Qt.ItemDataRole.ToolTipRole))) == norm(target)), -1)
                    if index < 0:
                        continue
                    self.timer.stop()
                    self.status.setText(self.provider.filename + '  ·  ' + box.itemText(index))
                    box.setCurrentIndex(index)
                    return
                if item.text(2) and norm(item.toolTip(2)) == norm(target) and target:
                    self.timer.stop()
                    self.status.setText(self.provider.filename+'  ·  '+item.text(2))
                    return
        if self.remaining <= 0:
            self.timer.stop()
            self.status.setText('DDS choice could not be verified. Check the texture list below.')


class MeshPanel(QWidget):
    def __init__(self,pane,viewer):
        super().__init__(pane)
        self.pane = pane
        self.viewer = viewer
        self.rows = []
        self.partial = True
        self.key = norm(viewer.sources.virtual_path)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        head = QHBoxLayout()
        head.addWidget(QLabel('Meshes:'))
        self.filter = QComboBox()
        self.filter.addItems(['Winning files','All files'])
        self.filter.currentIndexChanged.connect(self.populate)
        head.addWidget(self.filter,1)
        self.count = QLabel('Indexing…')
        self.count.setMaximumWidth(250)
        self.filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.filter.setMinimumContentsLength(12)
        head.addWidget(self.count)
        button(head,'Refresh',self.refresh)
        layout.addLayout(head)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Mesh','Status','Mod'])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(98)
        self.tree.setMaximumHeight(260)
        for col in (0,2):
            self.tree.header().setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemDoubleClicked.connect(self.preview)
        self.tree.itemSelectionChanged.connect(self.controls)
        layout.addWidget(self.tree)
        actions = QHBoxLayout()
        self.open = button(actions,'Preview Mesh',self.preview)
        self.hidebtn = button(actions,'Hide Other Copies',lambda:self.change(False))
        self.restore = button(actions,'Unhide',lambda:self.change(True))
        self.explore = button(actions,'Open in Explorer',lambda:explore(self.selected()[2]))
        actions.addStretch()
        layout.addLayout(actions)
        self.controls()
        viewer.index.results.connect(self.receive)
        viewer.index.progress.connect(self.progress)
        pane.layout().addWidget(self)

    def progress(self,text):
        if text:
            self.count.setToolTip(text)
            self.count.setText(self.count.fontMetrics().elidedText(text,Qt.TextElideMode.ElideMiddle,245))
        else:
            self.summary()

    def refresh(self):
        self.viewer.refreshSources()

    def receive(self,key,rows,info):
        if key != self.key:
            return
        self.rows = rows
        self.info = info
        self.partial = bool(info)
        old = self.filter.currentText()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItems(['Winning files','All files']+sorted({r[1] for r in rows},key=str.lower))
        self.filter.setCurrentText(old)
        self.filter.blockSignals(False)
        self.populate()

    def summary(self):
        self.count.setText(f'{self.tree.topLevelItemCount():,} matches  '+getattr(self,'info',''))

    def populate(self):
        previous = self.selected()
        chosen = None
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        mode = self.filter.currentIndex()
        for row in self.rows:
            name,owner,path,packed,hidden,win = row
            if (mode == 0 and not win) or (mode > 1 and owner != self.filter.currentText()):
                continue
            item = QTreeWidgetItem([name,'Hidden' if hidden else 'Checking' if win and self.partial else 'Winning' if win else 'Overwritten',
                                    owner+(' · '+Path(path).name if packed else '')])
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            item.setToolTip(0,name)
            item.setToolTip(2,path)
            self.tree.addTopLevelItem(item)
            if previous and row[:3] == previous[:3]:
                chosen = item
        self.tree.setUpdatesEnabled(True)
        self.summary()
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(chosen or self.tree.topLevelItem(0))
        self.controls()

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def others(self,hidden):
        row = self.selected()
        return [(r[1],r[2]) for r in self.rows if row and r[0]==row[0] and not r[3]
                and r[4]==hidden and r[1] not in (GAME_DATA_OWNER,'Overwrite') and (hidden or r[2]!=row[2])]

    def controls(self):
        row = self.selected()
        self.open.setEnabled(bool(row and not row[4]))
        self.explore.setEnabled(bool(row))
        self.hidebtn.setEnabled(not getattr(self,'partial',True) and bool(row and not row[4] and self.others(False)))
        self.restore.setEnabled(not getattr(self,'partial',True) and bool(self.others(True)))

    def change(self,restore):
        if rename(self,self.viewer.organizer,self.others(restore),restore):
            self.refresh()

    def preview(self,*_):
        row = self.selected()
        if not row or row[4] or not self.pane.currentProvider():
            return
        try:
            view = native_widget(self.viewer.organizer,row)
            if view is None:
                raise RuntimeError('No preview returned.')
            window = MeshWindow(self,view,row,self.pane.currentProvider())
            window.show()
        except Exception as exc:
            QMessageBox.warning(self,'NIF Preview',str(exc))

