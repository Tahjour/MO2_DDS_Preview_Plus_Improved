// MO2 2.5.2 x64. Borrow MO2's already initialized preview plugin. Never load a second one.
#include <QApplication>
#include <QThread>
#include <QWidget>
#include <set>
#include "ipluginpreview.h"

extern "C" __declspec(dllexport) QWidget* previewMesh(
    QObject* instance, const wchar_t* path, const char* bytes, int size) noexcept {
    if (!instance || !path || !qApp || QThread::currentThread() != qApp->thread())
        return nullptr;
    try {
        auto* preview = qobject_cast<MOBase::IPluginPreview*>(instance);
        if (!preview || !instance->inherits("PreviewNif")) return nullptr;
        auto name = QString::fromWCharArray(path);
        const QSize bounds(1400, 900);
        if (bytes && size > 0 && preview->supportsArchives())
            return preview->genDataPreview(QByteArray(bytes, size), name, bounds);
        return bytes ? nullptr : preview->genFilePreview(name, bounds);
    } catch (...) {
        return nullptr;
    }
}
