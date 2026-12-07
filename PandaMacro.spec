# -*- mode: python ; coding: utf-8 -*-
"""Cấu hình PyInstaller tối ưu dung lượng cho Panda Macro (Windows 64-bit).

Lọc bỏ các DLL / plugin Qt và module Python không sử dụng để giảm mạnh dung lượng
file EXE khi tải về và tăng tốc độ khởi động.
"""

EXCLUDES = [
    "PIL", "Pillow",
    "tkinter", "unittest", "pydoc", "doctest", "sqlite3",
    "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc",
    "curses", "lib2to3", "ensurepip", "venv", "pip", "setuptools", "pkg_resources",
    "numpy.testing", "numpy.f2py", "numpy.distutils", "numpy.polynomial",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel",
    "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtTest",
    "PySide6.QtPrintSupport", "PySide6.QtDBus", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtWebSockets", "PySide6.QtNfc", "PySide6.QtRemoteObjects",
]

DROP_BINARY_SUBSTRINGS = (
    "opengl32sw.dll",
    "d3dcompiler",
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6opengl",
    "qt6virtualkeyboard",
    "qt6shadertools",
    "qt6designer",
    "qt6dbus",
    "qt6printsupport",
    "qt6multimedia",
    "qt6sql",
    "qt6websockets",
    "qt6webchannel",
    "qdirect2d.dll",
    "qminimal.dll",
    "qoffscreen.dll",
    "qgif.dll",
    "qwbmp.dll",
    "qwebp.dll",
    "qtiff.dll",
    "qicns.dll",
    "qtga.dll",
    "qpdf.dll",
    "qtvirtualkeyboard",
    "qwindowsvistastyle.dll",
    "libcrypto-3",
    "libssl-3",
    "_ssl.",
    "_sqlite3.",
    "tcl",
    "tk8",
    "pyexpat.",
)

DROP_DATA_SUBSTRINGS = (
    "translations\\",
    "translations/",
    "qml\\",
    "qml/",
)


def _keep_binary(entry) -> bool:
    name = (entry[0] or "").lower()
    src = (entry[1] or "").lower()
    for bad in DROP_BINARY_SUBSTRINGS:
        if bad in name or bad in src:
            return False
    return True


def _keep_data(entry) -> bool:
    name = (entry[0] or "").lower()
    if name.endswith(".qm") or name.endswith(".pyi"):
        return False
    for bad in DROP_DATA_SUBSTRINGS:
        if bad in name:
            return False
    return True


a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("resources/check.svg", "resources"),
        ("resources/chevron_down.svg", "resources"),
        ("resources/pandamacro.ico", "resources"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)

a.binaries = [b for b in a.binaries if _keep_binary(b)]
a.datas = [d for d in a.datas if _keep_data(d)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PandaMacro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["resources/pandamacro.ico"],
)
