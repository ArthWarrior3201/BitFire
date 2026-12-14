# PyInstaller spec - build with:  pyinstaller packaging/bitfire.spec
import os
import sys
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for pkg in ("libusb_package", "lz4"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
hiddenimports += ["serial.tools.list_ports", "usb.backend.libusb1", "Cryptodome.Cipher.AES"]

a = Analysis(["launcher.py"], pathex=[os.path.abspath(os.path.join(SPECPATH, ".."))], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports,
             excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick"])
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BitFire", console=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="BitFire")
    app = BUNDLE(coll, name="BitFire.app", bundle_identifier="app.bitfire.BitFire",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.1.0"})
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="BitFire", console=False, upx=False)
