"""Regenerate bitfire/gui/assets/icon.{png,ico,icns}:  python packaging/make_icons.py"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from bitfire.gui.icon import render  # noqa: E402

app = QGuiApplication(sys.argv)
out = os.path.join(os.path.dirname(__file__), "..", "bitfire", "gui", "assets")
os.makedirs(out, exist_ok=True)
png = os.path.join(out, "icon.png")
render(1024).save(png)
img = Image.open(png)
img.save(os.path.join(out, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(os.path.join(out, "icon.icns"))
print("icons written to", os.path.abspath(out))
