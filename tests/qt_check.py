"""Exercise Qt rendering and host-driven destruction against MO2's local DLLs."""
import os, sys, types, zipfile, tempfile, time, gc, ctypes
from pathlib import Path
base=Path(__file__).resolve().parents[1]
mo=Path(r'D:\Games\!Modding\MO2')
sys.path[:0]=[str(base),str(mo/'plugins/plugin_python/libs'),str(mo/'plugins/data')]
lib=os.add_dll_directory(str(mo/'dlls'))
os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"]=str(mo/'platforms')
from PyQt6.QtCore import Qt,QSettings,QCoreApplication,QEvent,qInstallMessageHandler,QStandardPaths
from PyQt6.QtWidgets import QApplication,QDialog,QVBoxLayout
from PyQt6 import sip
from test_dds_sources import FakeOrganizer,FakeMod
mobase=types.ModuleType('mobase')
mobase.IPluginPreview=object
mobase.IPlugin=object
mobase.VersionInfo=mobase.PluginSetting=object
mobase.__file__=__file__
mobase.IOrganizer=object
mobase.IPluginTool=object
mobase.ModState=types.SimpleNamespace(ACTIVE=1)
sys.modules['mobase']=mobase
import DDSPreview as dd
import importlib.util
spec=importlib.util.spec_from_file_location('ModFilesTab',base/'ModFilesTab/__init__.py',submodule_search_locations=[str(mo/'plugins/ModFilesTab')])
tab=importlib.util.module_from_spec(spec)
sys.modules['ModFilesTab']=tab
spec.loader.exec_module(tab)
tab.__path__.append(str(mo/'plugins/ModFilesTab')) if hasattr(tab,'__path__') else None
import traceback
errors=[]
def uncaught(*args):
    traceback.print_exception(*args)
    errors.append(str(args[1]))
sys.excepthook=uncaught
app=QApplication([])
QStandardPaths.setTestModeEnabled(True)
warnings=[]
def log(t,ctx,msg):
    if 'texture' in msg.lower() or 'context' in msg.lower():
        warnings.append(msg)
    print(msg[:240])
qInstallMessageHandler(log)
def pump(ms=120):
    until=time.monotonic()+ms/1000
    while time.monotonic()<until:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        time.sleep(.004)
tmp=tempfile.TemporaryDirectory()
root=Path(tmp.name)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
dd.QSettings=lambda *args:QSettings(str(root/'test.ini'),QSettings.Format.IniFormat)
org=FakeOrganizer(root,['B','A'],{},['A','B'])
org.mod_list.priority=lambda n:ord(n)
org.pluginList=lambda:types.SimpleNamespace(pluginNames=lambda:[])
key='textures/previewnif/loose_vs_archive.dds'
with zipfile.ZipFile(sys.argv[1]) as z:
    data=z.read(next(x for x in z.namelist() if x.endswith(key)))
    for name in ['A','B']:
        folder=root/'mods'/name
        org.mod_list.mods[name]=FakeMod(folder)
        path=folder/key
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
        (folder/'meshes').mkdir()
        (folder/'meshes/a.nif').write_bytes(z.read(next(x for x in z.namelist() if x.endswith('cases.nif'))))
plugin=dd.DDSPreview()
plugin.pluginSetting=lambda name: 'RGBA' if name=='channels' else 0
plugin.init(org)
tab._LOG_ENABLED=False
assert tab._load_dds_modules()
from dds_plus.service import service
idx=service(org)
idx.path=str(root/'db')
try:
    ctypes.CDLL(str(base/'dds_plus/nif_bridge.dll'))
    for n in range(3):
        host=QDialog()
        host.resize(1320,820)
        view=plugin.genFilePreview(str(path),host.size())
        QVBoxLayout(host).addWidget(view)
        view.setSplitPreview(True)
        host.show()
        pump(300)
        assert view.left_pane.current_widget.texture.isCreated()
        assert view.right_pane.current_widget.texture.isCreated()
        view.left_pane.selectRelativeProvider(1)
        pump()
        panel=view.panels[0]
        print('mesh results',panel.count.text(),panel.rows[:2])
        assert panel.tree.topLevelItemCount()==1
        panel.filter.setCurrentIndex(1)
        assert panel.tree.topLevelItemCount()==2
        panel.filter.setCurrentIndex(2)
        assert panel.tree.topLevelItemCount()==1
        sip.delete(host)
        pump()
        host=QDialog()
        tex=dd.DDSFile.fromFile(str(path))
        tex.load()
        host.resize(700,540)
        child=tab.DDSWidget(tex,tab.DDSOptions())
        QVBoxLayout(host).addWidget(child)
        host.show()
        pump()
        assert child.texture.isCreated()
        sip.delete(host)
        gc.collect()
        pump()
    from PyQt6.QtWidgets import QTreeWidget,QTreeWidgetItem,QComboBox
    from dds_plus.ui import MeshWindow, rename, QMessageBox
    org.mod_list.getMod('A').path.joinpath(key).exists()
    old = QMessageBox.question
    QMessageBox.question = lambda *args: QMessageBox.StandardButton.Yes
    try:
        assert rename(None,org,[('B',str(path))],False)
        assert not path.exists()
        assert rename(None,org,[('B',str(path)+'.mohidden')],True)
        assert path.exists()
    finally:
        QMessageBox.question = old
    provider = dd.resolve_dds_sources(org,str(path),include_archives=False).current_provider()
    tree=QTreeWidget()
    tree.setColumnCount(3)
    item=QTreeWidgetItem([key,'Base',''])
    tree.addTopLevelItem(item)
    box=QComboBox()
    box.addItems(['Winning','Selected'])
    box.setItemData(1,str(path),Qt.ItemDataRole.ToolTipRole)
    tree.setItemWidget(item,2,box)
    host=QDialog()
    QVBoxLayout(host).addWidget(tree)
    w=MeshWindow(None,host,('mesh.nif',),provider)
    w.show()
    host.show()
    pump(250)
    assert box.currentIndex()==1
    w.choose(True)
    pump(250)
    assert box.currentIndex()==0
    sip.delete(w)
    from PyQt6.QtWidgets import QMainWindow,QTreeView
    from PyQt6.QtGui import QStandardItemModel,QStandardItem
    from dds_plus.compact import Compact
    class ModInfoDialog(QDialog): pass
    main=QMainWindow()
    plugin._uiReady(main)
    dlg=ModInfoDialog(main)
    tree=QTreeView(dlg)
    tree.setObjectName('filetree')
    model=QStandardItemModel(tree)
    item=QStandardItem(path.name)
    item.setData(str(path),Qt.ItemDataRole.UserRole+1)
    model.appendRow(item)
    tree.setModel(model)
    QVBoxLayout(dlg).addWidget(tree)
    dlg.resize(1100,700)
    dlg.show()
    pump(150)
    tree.setCurrentIndex(model.index(0,0))
    pump(370)
    preview=dlg.findChild(Compact)
    assert preview and preview.image and preview.image.texture.isCreated()
    preview.openPreview()
    pump(300)
    assert dlg.findChild(dd.DdsPreviewWidget).left_pane.currentProvider().physical_path==str(path)
    sip.delete(dlg)
    pump()
    # MO2 uses a QFileSystemModel on the Filetree, with a real filesystem root.
    from PyQt6.QtGui import QFileSystemModel
    dlg=QDialog()
    dlg.setObjectName('ModInfoDialog')
    tree=QTreeView(dlg)
    tree.setObjectName('filetree')
    fs=QFileSystemModel(tree)
    tree.setModel(fs)
    tree.setRootIndex(fs.setRootPath(str(path.parent)))
    QVBoxLayout(dlg).addWidget(tree)
    dlg.resize(1040,690)
    dlg.show()
    tree.setFocus()
    pump(250)
    tree.setCurrentIndex(fs.index(str(path)))
    pump(460)
    panel=dlg.findChild(Compact)
    assert panel is not None and panel.isVisible() and panel.image.texture.isCreated()
    panel.openPreview()
    pump(250)
    assert dlg.findChild(dd.DdsPreviewWidget).left_pane.currentProvider().physical_path==str(path)
    sip.delete(dlg)
    pump()
    print("QFileSystemModel compact preview + full handoff passed")
    assert not errors,errors
    assert not warnings,warnings
    print('GL TEST PASSED')
finally:
    idx.shutdown()
    tmp.cleanup()

