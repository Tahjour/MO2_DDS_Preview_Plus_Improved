"""Inline preview for MO2's own Mod Information > Filetree."""
from pathlib import Path
from PyQt6 import sip
from PyQt6.QtCore import qInfo, QEvent, QObject, Qt, QTimer, QAbstractProxyModel
from PyQt6.QtWidgets import (QApplication, QDialog, QTreeView, QWidget, QSplitter, QLabel,
                             QVBoxLayout, QHBoxLayout, QPushButton)
from .service import service


class FiletreeWatch(QObject):
    def __init__(self, main, plugin, renderer, loader, org):
        super().__init__(main)
        self.main = main
        self.arguments = plugin, renderer, loader, org
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.attach)
        main.installEventFilter(self)
        QApplication.instance().focusChanged.connect(self.onFocus)

    def onFocus(self, old, current):
        if current is not None and isinstance(current,QTreeView) and current.objectName()=='filetree':
            self.timer.start(0)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ChildAdded:
            self.timer.start(40)
        return False

    def attach(self):
        # The host can close or rebuild a dialog while this queued check waits.
        try:
            self._attach()
        except (RuntimeError, AttributeError, TypeError) as exc:
            print('DDS Filetree attach:',exc)

    def _attach(self):
        for dialog in QApplication.topLevelWidgets():
            if not isinstance(dialog,QDialog) and dialog.objectName()!='ModInfoDialog':
                continue
            tree = dialog.findChild(QTreeView,'filetree')
            if tree is None or tree.window() != dialog or tree.property('ddsInline'):
                continue
            parent = tree.parentWidget()
            layout = parent.layout()
            if not layout or tree.selectionModel() is None:
                qInfo('DDS Filetree: awaiting layout and selection model')
                continue
            splitter = QSplitter(Qt.Orientation.Horizontal,parent)
            item = layout.replaceWidget(tree,splitter)
            if item is None:
                qInfo('DDS Filetree: no layout slot')
                splitter.deleteLater()
                continue
            tree.setProperty('ddsInline',True)
            splitter.addWidget(tree)
            panel = Compact(tree,*self.arguments)
            splitter.addWidget(panel)
            splitter.setStretchFactor(0,3)
            splitter.setStretchFactor(1,2)
            panel.hide()
            tree.show()
            splitter.show()
            dialog._dds_compact = panel
            qInfo('DDS Filetree: attached')


class Compact(QWidget):
    def __init__(self, tree, plugin, renderer, loader, org):
        super().__init__(tree.parentWidget())
        self.tree,self.plugin,self.renderer,self.loader,self.org = tree,plugin,renderer,loader,org
        self.box = QVBoxLayout(self)
        head = QHBoxLayout()
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        head.addWidget(self.caption,1)
        launch = QPushButton('Open Full Preview')
        launch.setAutoDefault(False)
        launch.clicked.connect(self.openPreview)
        head.addWidget(launch)
        self.box.addLayout(head)
        self.setMinimumWidth(320)
        self.image = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.updateImage)
        tree.clicked.connect(self.changed)
        tree.selectionModel().currentChanged.connect(self.changed)
        tree.model().modelReset.connect(self.changed)
        self.changed()

    def changed(self,*_):
        self.timer.start(180)

    def updateImage(self):
        try:
            if sip.isdeleted(self.tree):
                return
            idx = self.tree.currentIndex().siblingAtColumn(0)
            while idx.isValid() and isinstance(idx.model(),QAbstractProxyModel):
                idx = idx.model().mapToSource(idx)
            path = idx.data(Qt.ItemDataRole.UserRole+1) if idx.isValid() else ''
            if idx.isValid() and hasattr(idx.model(),'filePath'):
                path = idx.model().filePath(idx)
            if self.image is not None:
                self.image.cleanup()
                self.image.hide()
                self.box.removeWidget(self.image)
                self.image.deleteLater()
                self.image = None
            if idx.isValid() and str(idx.data()).lower().endswith('.dds') and not (isinstance(path,str) and Path(path).is_file()):
                # QFileSystemModel.FilePathRole is Qt::UserRole+1.
                path = idx.data(Qt.ItemDataRole.UserRole+1)
                if not path:
                    names = []
                    walk = idx
                    root = self.tree.rootIndex()
                    while walk.isValid() and walk != root:
                        names.append(str(walk.data()))
                        walk = walk.parent()
                    directory = root.data(Qt.ItemDataRole.UserRole+1)
                    if directory:
                        path = str(Path(directory).joinpath(*reversed(names)))
            if not isinstance(path,str) or not path.lower().endswith('.dds') or not Path(path).is_file():
                self.hide()
                return
            self.path = path
            dds = self.loader.fromFile(path)
            dds.load()
            self.image = self.renderer(dds,self.plugin.options,parent=self)
            self.box.addWidget(self.image,1)
            self.caption.setText(Path(path).name+'  ·  '+dds.getDescription())
            self.show()
            self.parentWidget().setSizes([3*max(self.tree.width(),320),2*max(self.tree.width(),320)])
            index = service(self.org)
            if index.current is None:
                index.request('')
        except Exception as exc:
            qInfo('DDS Filetree: '+str(exc))
            self.hide()

    def openPreview(self):
        dlg = QDialog(self.window())
        dlg.setWindowTitle(Path(self.path).name)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.resize(1500,940)
        try:
            QVBoxLayout(dlg).addWidget(self.plugin.genFilePreview(self.path,dlg.size()))
            dlg.show()
        except Exception as exc:
            dlg.deleteLater()
            self.caption.setText(str(exc))

