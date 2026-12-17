"""Keep GL cleanup independent of the lifetime of the Python widget wrapper."""
import weakref
from PyQt6.QtCore import QObject, Qt
from PyQt6.QtGui import QOffscreenSurface, QOpenGLContext
from PyQt6.QtWidgets import QApplication


class Resources(QObject):
    def __init__(self, widget):
        super().__init__()
        self.owner = weakref.ref(widget)
        self.ctx = widget.context()
        self.surface = QOffscreenSurface(self.ctx.screen())
        self.surface.setFormat(self.ctx.format())
        self.surface.create()
        self.items = []
        self.ctx.aboutToBeDestroyed.connect(self.release, Qt.ConnectionType.DirectConnection)
        # Parent destruction precedes destruction of the child QOpenGLWidget.
        parent = widget.parentWidget()
        if parent is not None:
            parent.destroyed.connect(self.release)
        QApplication.instance().aboutToQuit.connect(self.release)
        widget.destroyed.connect(self.release)

    def capture(self, widget):
        self.items = [getattr(widget, key, None) for key in
                      ('texture','vbo','vao','program','transparencyProgram','transparecyProgram')]

    def release(self, *_):
        if not self.items:
            return
        previous = QOpenGLContext.currentContext()
        before = previous.surface() if previous else None
        switched = previous != self.ctx
        if switched and not self.ctx.makeCurrent(self.surface):
            print('DDS Preview: could not activate the owning GL context')
            return
        try:
            items, self.items = self.items, []
            for obj in items:
                if obj is None:
                    continue
                try:
                    if hasattr(obj, 'destroy'):
                        if obj.isCreated():
                            obj.destroy()
                    else:
                        obj.release()
                        obj.removeAllShaders()
                        obj.deleteLater()
                except RuntimeError as exc:
                    print('DDS cleanup:', exc)
            widget = self.owner()
            if widget is not None and getattr(widget, '_resources', None) is self:
                widget.clean = True
                for key in ('texture','vbo','vao','program','transparencyProgram','transparecyProgram'):
                    if hasattr(widget, key):
                        setattr(widget,key,None)
            items.clear()
        finally:
            if switched:
                self.ctx.doneCurrent()
                if previous is not None and before is not None:
                    previous.makeCurrent(before)
            self.surface.destroy()

