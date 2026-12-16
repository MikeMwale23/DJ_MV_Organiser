# PyInstaller build recipe for DJ MV Organiser (run from the repository root):
#   pyinstaller packaging/djmv.spec --noconfirm --clean
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = "DJ MV Organiser"

datas = [
    (os.path.join(ROOT, "assets"), "assets"),
    (os.path.join(ROOT, "docs", "USER_GUIDE.md"), "docs"),
]
datas += collect_data_files("_soundfile_data")
binaries = collect_dynamic_libs("soundfile") + collect_dynamic_libs("_soundfile_data") + collect_dynamic_libs("miniaudio")

# Parts of Qt the app doesn't use; leaving them out keeps the download small.
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DExtras", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtQuick3D", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtDesigner", "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtLocation",
    "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtTest",
    "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtSql", "PySide6.QtNetworkAuth",
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest",
]

a = Analysis(
    [os.path.join(ROOT, "run_app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=["_miniaudio", "mutagen.id3", "mutagen.mp4", "mutagen.flac", "mutagen.oggvorbis",
                   "mutagen.oggopus", "mutagen.aiff", "mutagen.wave", "mutagen.asf"],
    excludes=excludes,
    noarchive=False,
)
# Drop Qt pieces that come in through plugins but are never used (QML, Quick, PDF, virtual keyboard).
_DROP = ("qt6quick", "qt6qml", "qt6pdf", "virtualkeyboard", "qpdf", "qtquick", "qt6webengine", "qt63d",
         "qt6multimedia", "qt6qmlmodels", "opengl32sw")


def _keep(entry):
    name = entry[0].replace("\\", "/").lower()
    return not any(d in name for d in _DROP)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    icon=os.path.join(ROOT, "assets", "icon.ico"),
    console=False,
    disable_windowed_traceback=False,
    upx=False,
    version=os.path.join(ROOT, "packaging", "version_info.txt") if os.path.exists(
        os.path.join(ROOT, "packaging", "version_info.txt")) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP)

# PyInstaller's bootloader reserves about 2 MB of stack, which the built app overflowed inside libsndfile's
# MP3 encoder. Raise it for the app, its threads and its heat scan worker processes.
if sys.platform == "win32":
    sys.path.insert(0, os.path.join(ROOT, "packaging"))
    from set_stack_size import set_stack_size
    _old, _new = set_stack_size(os.path.join(DISTPATH, APP, APP + ".exe"))
    print(f"Stack reserve {_old // 1024} KB -> {_new // 1024} KB")
