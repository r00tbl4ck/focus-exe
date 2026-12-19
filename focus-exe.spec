# PyInstaller spec for a standalone Focus.exe build.
#   Linux:   pyinstaller --noconfirm focus-exe.spec   ->  dist/focus-exe/focus-exe
#   Windows: pyinstaller --noconfirm focus-exe.spec   ->  dist\focus-exe\focus-exe.exe
import sys

block_cipher = None
excluded = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick3D", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtDesigner",
    "tkinter",
]

a = Analysis(
    ["focus.py"],
    pathex=[],
    binaries=[],
    datas=[("assets", "assets")],
    hiddenimports=["PySide6.QtSvg", "PySide6.QtMultimedia", "PySide6.QtNetwork", "PySide6.QtDBus"],
    excludes=excluded,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="focus-exe",
    console=False,
    icon="assets/focus-exe.ico" if sys.platform == "win32" else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="focus-exe")
