# PyInstaller spec - build with:  pyinstaller packaging/bitfire.spec
# Produces a self-contained app: no Python needed on the user's computer.
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ASSETS = os.path.join(ROOT, "bitfire", "gui", "assets")
VERSION = "1.0.0"

datas, binaries, hiddenimports = [(ASSETS, "bitfire/gui/assets")], [], []
for pkg in ("libusb_package", "lz4"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
hiddenimports += ["serial.tools.list_ports", "usb.backend.libusb1", "Cryptodome.Cipher.AES"]

a = Analysis([os.path.join(SPECPATH, "launcher.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports,
             excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
                       "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf"])
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BitFire", console=False,
              icon=os.path.join(ASSETS, "icon.icns"))
    coll = COLLECT(exe, a.binaries, a.datas, name="BitFire")
    app = BUNDLE(coll, name="BitFire.app", icon=os.path.join(ASSETS, "icon.icns"),
                 bundle_identifier="io.github.arthwarrior3201.bitfire",
                 info_plist={
                     "NSHighResolutionCapable": True,
                     "CFBundleShortVersionString": VERSION,
                     "CFBundleVersion": VERSION,
                     "LSMinimumSystemVersion": "11.0",
                     "CFBundleDocumentTypes": [{"CFBundleTypeName": "Firmware package",
                                                "CFBundleTypeRole": "Viewer",
                                                "LSItemContentTypes": ["public.zip-archive"],
                                                "LSHandlerRank": "Alternate"}],
                 })
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="BitFire", console=False, upx=False,
              icon=os.path.join(ASSETS, "icon.ico"))
