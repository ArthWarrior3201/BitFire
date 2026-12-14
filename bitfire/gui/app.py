"""BitFire desktop app (PySide6) - macOS & Windows."""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback

from PySide6.QtCore import QRectF, QSettings, Qt, QThread, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QStandardItem,
                           QStandardItemModel)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QCompleter, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from ..samsung import csc as csc_codes
from ..samsung import device, fus, odin, package, versions
from . import icon
from .style import STYLE

MANUFACTURERS = [
    ("Samsung", None),
    ("Google Pixel", "Coming later: Pixel factory images need an unlocked bootloader to flash."),
    ("Motorola", "Not available: Motorola has no public firmware server."),
    ("OnePlus / OPPO / realme", "Not available: no public, per-device firmware server."),
    ("Xiaomi / Redmi / POCO", "Not available: Xiaomi's flash tools need Mi-account authorisation."),
    ("Huawei / Honor", "Not available: firmware needs a carrier-signed authorisation."),
    ("Sony / Nokia / LG / others", "Not available: no public firmware server."),
]

DOWNLOAD_MODE_STEPS = (
    "<b>Put the phone in Download mode</b><br>"
    "1 · Turn the phone <b>off</b> and unplug it.<br>"
    "2 · Hold <b>Volume Up + Volume Down</b> and plug the USB cable into this computer.<br>"
    "3 · On the blue warning screen press <b>Volume Up</b>.<br>"
    "<span style='color:#8f929b'>BitFire starts automatically as soon as it sees the phone.</span>"
)


# --------------------------------------------------------------------------- helpers

class Worker(QThread):
    progress = Signal(object, object, str)
    log = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args
        self.cancel = threading.Event()

    def run(self):
        try:
            self.done.emit(self.fn(self, *self.args))
        except Exception as e:  # noqa: BLE001 - surfaced to the user
            if not isinstance(e, (fus.FUSError, fus.Cancelled, device.DeviceError, versions.VersionError,
                                  package.PackageError, odin.OdinError)):
                traceback.print_exc()
            self.failed.emit(str(e) or e.__class__.__name__)


class RateMeter:
    """Speed + time-left text for progress bars."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.t0, self.b0, self.speed = None, 0, 0.0

    def text(self, done: int, total: int) -> str:
        now = time.monotonic()
        if self.t0 is None:
            self.t0, self.b0 = now, done
            return ""
        dt = now - self.t0
        if dt < 0.8:
            return ""
        self.speed = (done - self.b0) / dt
        if self.speed <= 0:
            return ""
        left = (total - done) / self.speed
        m, s = divmod(int(left), 60)
        h, m = divmod(m, 60)
        eta = f"{h}h {m:02d}m" if h else (f"{m}m {s:02d}s" if m else f"{s}s")
        return f"{self.speed / 1e6:.1f} MB/s · {eta} left"


def _gb(n: int | None) -> str:
    return f"{n / 1e9:.2f} GB" if n else ""


def banner(html: str, kind: str = "info") -> QLabel:
    lab = QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.RichText)
    lab.setObjectName(f"banner_{kind}")
    lab.setOpenExternalLinks(True)
    return lab


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def button(text: str, name: str = "secondary", slot=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def card(name: str = "card") -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(10)
    return f, lay


def restyle(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def app_icon() -> QIcon:
    path = os.path.join(os.path.dirname(__file__), "assets", "icon.png")
    if os.path.exists(path):
        return QIcon(path)
    return QIcon(QPixmap.fromImage(icon.render(256)))


class Page(QWidget):
    """Scrollable page with a title and subtitle."""

    def __init__(self, title: str, subtitle: str):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("page")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(36, 30, 36, 30)
        self.lay.setSpacing(16)
        self.lay.addWidget(label(title, "h1"))
        self.lay.addWidget(label(subtitle, "sub", wrap=True))


# --------------------------------------------------------------------------- state

class PhoneState:
    def __init__(self):
        self.model = ""
        self.csc = ""
        self.device_id = ""
        self.current = ""

    def current_build(self) -> versions.BuildVersion | None:
        try:
            return versions.FirmwareVersion.parse(self.current).build
        except versions.VersionError:
            return None


# --------------------------------------------------------------------------- 1 · device

class DevicePage(Page):
    ready = Signal()

    def __init__(self, state: PhoneState, settings: QSettings):
        super().__init__("Your phone", "Pick the manufacturer and model. Connect the phone and BitFire "
                                       "reads everything else for you.")
        self.state, self.settings = state, settings
        self.worker: Worker | None = None

        hero, hl = card("hero")
        row = QHBoxLayout()
        txt = QVBoxLayout()
        txt.addWidget(label("⚡  Detect over USB", "h2"))
        txt.addWidget(label("Phone on and unlocked, USB cable plugged in, Auto Blocker off. "
                            "Fills in the model, CSC, IMEI and installed firmware.", "muted", wrap=True))
        row.addLayout(txt, 1)
        self.read_btn = button("Detect phone", "primary", self.read_usb)
        row.addWidget(self.read_btn, 0, Qt.AlignVCenter)
        hl.addLayout(row)
        self.status = label("", "muted", wrap=True)
        hl.addWidget(self.status)
        self.lay.addWidget(hero)

        form_card, fl = card()
        fl.addWidget(label("PHONE DETAILS", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)

        self.maker = QComboBox()
        model = QStandardItemModel()
        for name, reason in MANUFACTURERS:
            it = QStandardItem(name if reason is None else f"{name}  ·  unavailable")
            it.setEnabled(reason is None)
            if reason:
                it.setToolTip(reason)
            model.appendRow(it)
        self.maker.setModel(model)

        self.model = QLineEdit(settings.value("model", ""))
        self.model.setPlaceholderText("e.g. SM-S928B")

        self.csc = QComboBox()
        self.csc.setEditable(True)
        self.csc.setInsertPolicy(QComboBox.NoInsert)
        for code in sorted(csc_codes.CSC_CODES):
            self.csc.addItem(csc_codes.label(code), code)
        comp = QCompleter(self.csc.model(), self)
        comp.setFilterMode(Qt.MatchContains)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.csc.setCompleter(comp)
        self.csc.lineEdit().setPlaceholderText("Search country or code, e.g. EUX, India, Verizon…")
        self.csc.setCurrentIndex(-1)
        saved = settings.value("csc", "")
        if saved:
            self.csc.setEditText(csc_codes.label(saved))

        self.imei = QLineEdit()
        self.imei.setPlaceholderText("15 digits · dial *#06#")
        self.current = QLineEdit()
        self.current.setPlaceholderText("e.g. S928BXXU3AXK1")

        fields = [
            ("Manufacturer", self.maker, ""),
            ("Model number", self.model, "Settings › About phone › Model number"),
            ("CSC region", self.csc, f"Any CSC works - {len(csc_codes.CSC_CODES)} listed, or type your own"),
            ("IMEI", self.imei, "Dial *#06#. Wi-Fi-only models: use the serial number. Sent only to Samsung."),
            ("Installed firmware", self.current, "Settings › About phone › Software information › Build number"),
        ]
        for i, (name, w, hint) in enumerate(fields):
            grid.addWidget(label(name, "muted"), i * 2, 0, Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(w, i * 2, 1)
            if hint:
                grid.addWidget(label(hint, "tiny"), i * 2 + 1, 1)
        grid.setColumnStretch(1, 1)
        fl.addLayout(grid)
        self.lay.addWidget(form_card)

        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("Find updates  →", "big", self.submit))
        self.lay.addLayout(row)

        self.lay.addWidget(banner(
            "<b>Why the IMEI?</b> Samsung's update server only hands out firmware for a real phone "
            "(model + region + IMEI). Samsung never reveals an IMEI from a model number, so BitFire reads "
            "it from the phone over USB, or you type it in."))
        self.lay.addStretch()

    def csc_code(self) -> str:
        text = self.csc.currentText().strip().upper()
        return text.split()[0] if text else ""

    def read_usb(self):
        self.read_btn.setEnabled(False)
        self.status.setText("Looking for a Samsung phone on USB…")
        self.worker = Worker(lambda w: device.read_phone_info())
        self.worker.done.connect(self._got_info)
        self.worker.failed.connect(self._usb_failed)
        self.worker.start()

    def _got_info(self, info: device.PhoneInfo):
        self.read_btn.setEnabled(True)
        self.model.setText(info.model)
        self.csc.setEditText(csc_codes.label(info.csc))
        self.imei.setText(info.device_id)
        self.current.setText(info.firmware)
        self.status.setText(f"✅  Found {info.model} ({info.csc}) - running {info.firmware.split('/')[0]}")

    def _usb_failed(self, msg: str):
        self.read_btn.setEnabled(True)
        self.status.setText("")
        QMessageBox.warning(self, APP_NAME, msg)

    def submit(self):
        try:
            model = versions.normalize_model(self.model.text())
            self.model.setText(model)
            csc = self.csc_code()
            if len(csc) != 3 or not csc.isalnum():
                raise versions.VersionError("Choose or type the 3-character CSC region (e.g. EUX).")
            dev_id = fus.validate_device_id(self.imei.text())
            current = self.current.text().strip().upper()
            if not current:
                raise versions.VersionError("Enter the installed firmware build number "
                                            "(or click Detect phone), so BitFire only offers upgrades.")
            versions.FirmwareVersion.parse(current).build  # validates
        except (versions.VersionError, fus.FUSError) as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        self.settings.setValue("model", model)
        self.settings.setValue("csc", csc)
        self.state.model, self.state.csc, self.state.device_id, self.state.current = model, csc, dev_id, current
        self.ready.emit()


# --------------------------------------------------------------------------- 2 · updates

class UpdatesPage(Page):
    firmware_ready = Signal(str)

    def __init__(self, state: PhoneState, settings: QSettings):
        super().__init__("Official updates", "Only firmware newer than yours, straight from Samsung's servers.")
        self.state, self.settings = state, settings
        self.worker: Worker | None = None
        self.candidates: list[versions.UpdateCandidate] = []
        self.meter = RateMeter()

        self.summary = label("Fill in your phone first.", "chip")
        row = QHBoxLayout()
        row.addWidget(self.summary)
        row.addStretch()
        self.check_btn = button("↻  Check again", "secondary", self.check)
        row.addWidget(self.check_btn)
        self.lay.addLayout(row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Build", "Android / One UI", "Released", "Size", "Status"])
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(220)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 190)
        self.tree.setColumnWidth(2, 100)
        self.tree.setColumnWidth(3, 100)
        self.tree.itemSelectionChanged.connect(self._sel_changed)
        self.lay.addWidget(self.tree)

        dl_card, dl = card()
        r = QHBoxLayout()
        self.dest = label("", "muted")
        r.addWidget(self.dest, 1)
        r.addWidget(button("Change folder", "link", self.pick_folder))
        dl.addLayout(r)
        self.bar = QProgressBar()
        self.bar.setFormat("")
        dl.addWidget(self.bar)
        r = QHBoxLayout()
        self.status = label("", "muted", wrap=True)
        r.addWidget(self.status, 1)
        self.stop_btn = button("Pause", "secondary", lambda: self.worker and self.worker.cancel.set())
        self.stop_btn.setEnabled(False)
        r.addWidget(self.stop_btn)
        self.dl_btn = button("⬇  Download", "big", self.download)
        self.dl_btn.setEnabled(False)
        r.addWidget(self.dl_btn)
        dl.addLayout(r)
        self.lay.addWidget(dl_card)
        self._show_dest()

        self.lay.addWidget(banner(
            "Never a downgrade: older builds and lower bootloader revisions are never offered. "
            "Samsung usually keeps only the newest build downloadable; older ones show as "
            "<i>no longer served</i>. The download arrives encrypted (<code>.enc4</code>); BitFire turns "
            "it into a ready-to-flash <code>.zip</code> and deletes the <code>.enc4</code>."))
        self.lay.addStretch()

    @property
    def out_dir(self) -> str:
        return self.settings.value("download_dir", os.path.join(os.path.expanduser("~"), "Downloads", "BitFire"))

    def _show_dest(self):
        self.dest.setText(f"📁  Saves to  {self.out_dir}")

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Save firmware to", self.out_dir)
        if d:
            self.settings.setValue("download_dir", d)
            self._show_dest()

    def refresh_summary(self):
        s = self.state
        self.summary.setText(f"{s.model}  ·  {s.csc}  ·  installed {s.current.split('/')[0]}")

    def _busy(self, busy: bool):
        self.check_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        c = self._selected()
        self.dl_btn.setEnabled(not busy and c is not None and c.available is not False)

    def _selected(self) -> versions.UpdateCandidate | None:
        items = self.tree.selectedItems()
        return self.candidates[self.tree.indexOfTopLevelItem(items[0])] if items else None

    def _sel_changed(self):
        self._busy(bool(self.worker and self.worker.isRunning()))

    def check(self):
        if not self.state.model:
            return
        self.refresh_summary()
        s = self.state
        self.tree.clear()
        self.candidates = []
        self.status.setText("Asking Samsung for the firmware list…")
        self.bar.setRange(0, 0)
        self._busy(True)

        def job(w: Worker):
            xml = versions.fetch_version_xml(s.model, s.csc)
            cands = versions.list_upgrades(s.current, xml)
            if cands:
                client = fus.FUSClient()
                for c in cands[:10]:
                    try:
                        info = client.binary_inform(c.version, s.model, s.csc, s.device_id)
                        c.available, c.size_bytes = True, info.size
                    except fus.FUSError as e:
                        c.available, c.note = False, str(e)
            return cands

        self.worker = Worker(job)
        self.worker.done.connect(self._checked)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _checked(self, cands):
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.candidates = cands
        self.tree.clear()
        if not cands:
            self.status.setText("✅  You're up to date. Samsung has nothing newer for this phone.")
            self._busy(False)
            return
        for c in cands:
            b = c.version.build
            status = ("🔥 Latest · ready" if c.is_latest else "Ready") if c.available else (
                "No longer served" if c.available is False else "Not checked")
            it = QTreeWidgetItem([c.version.pda, c.os_label, b.date_label, _gb(c.size_bytes), status])
            if c.note:
                it.setToolTip(4, c.note)
            if c.available is False:
                for col in range(5):
                    it.setForeground(col, QColor("#5c5f68"))
            self.tree.addTopLevelItem(it)
        first = next((i for i, c in enumerate(cands) if c.available), None)
        if first is not None:
            self.tree.setCurrentItem(self.tree.topLevelItem(first))
        self.status.setText(f"{len(cands)} newer build(s). Pick one and press Download.")
        self._busy(False)

    def _failed(self, msg):
        self.bar.setRange(0, 100)
        self._busy(False)
        self.status.setText(f"⚠️  {msg}")

    def download(self):
        c = self._selected()
        if c is None:
            return
        s, out = self.state, self.out_dir
        self._busy(True)
        self.bar.setRange(0, 1000)
        self.meter.reset()

        def job(w: Worker):
            client = fus.FUSClient()
            info = client.binary_inform(c.version, s.model, s.csc, s.device_id)
            w.log.emit(f"Downloading {info.filename} from Samsung…")
            return fus.fetch_firmware(client, info, out, lambda d, t, l: w.progress.emit(d, t, l), w.cancel)

        self.worker = Worker(job)
        self.worker.progress.connect(self._progress)
        self.worker.log.connect(self.status.setText)
        self.worker.done.connect(self._downloaded)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _progress(self, done, total, stage):
        if stage != getattr(self, "_stage", None):
            self._stage = stage
            self.meter.reset()
        self.bar.setValue(int(done * 1000 / total) if total else 0)
        extra = self.meter.text(done, total)
        self.bar.setFormat(f"{stage}  {done * 100 / max(total, 1):.1f}%  ·  "
                           f"{done / 1e9:.2f} / {total / 1e9:.2f} GB" + (f"  ·  {extra}" if extra else ""))

    def _downloaded(self, zip_path):
        self._busy(False)
        self.bar.setValue(1000)
        self.bar.setFormat("Ready to flash")
        self.status.setText(f"✅  Saved {os.path.basename(zip_path)}")
        self.firmware_ready.emit(zip_path)


# --------------------------------------------------------------------------- 3 · flash

class DropZone(QFrame):
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        self.icon = QLabel()
        self.icon.setPixmap(QPixmap.fromImage(icon.render(56, with_tile=False)))
        self.icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.icon)
        self.title = label("Drop the firmware .zip here", "h2")
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        self.hint = label("or click to choose it · the .zip BitFire downloaded, as-is", "muted")
        self.hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.hint)

    def set_loaded(self, name: str, detail: str):
        self.title.setText(name)
        self.hint.setText(detail + "  ·  click to change")
        self.setProperty("loaded", True)
        restyle(self)

    def mousePressEvent(self, e):
        path, _ = QFileDialog.getOpenFileName(self, "Choose firmware", os.path.expanduser("~"),
                                              "Samsung firmware (*.zip *.tar.md5 *.tar)")
        if path:
            self.picked.emit(path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.setProperty("hover", True)
            restyle(self)

    def dragLeaveEvent(self, e):
        self.setProperty("hover", False)
        restyle(self)

    def dropEvent(self, e):
        self.setProperty("hover", False)
        restyle(self)
        urls = e.mimeData().urls()
        if urls:
            self.picked.emit(urls[0].toLocalFile())


class FlashPage(Page):
    def __init__(self, state: PhoneState):
        super().__init__("Flash", "Choose the official .zip, pick whether to factory reset, and flash. "
                                  "Nothing to unzip or decrypt by hand.")
        self.state = state
        self.worker: Worker | None = None
        self.pkg: package.FirmwarePackage | None = None
        self.meter = RateMeter()

        self.drop = DropZone()
        self.drop.picked.connect(self.load)
        self.lay.addWidget(self.drop)

        chips = QHBoxLayout()
        self.chips: dict[str, QLabel] = {}
        for comp in ("BL", "AP", "CP", "CSC", "HOME_CSC"):
            c = label(comp.replace("_", " "), "chip_off")
            self.chips[comp] = c
            chips.addWidget(c)
        chips.addStretch()
        self.lay.addLayout(chips)
        self.pkg_note = label("", "muted", wrap=True)
        self.pkg_note.setTextFormat(Qt.RichText)
        self.lay.addWidget(self.pkg_note)

        self.lay.addWidget(label("FACTORY RESET?", "section"))
        choices = QHBoxLayout()
        self.keep = QPushButton("🛡️   No - keep my data\n\nUpdates Android and One UI, keeps apps,\nphotos and accounts.  Uses HOME_CSC.")
        self.keep.setObjectName("choice")
        self.wipe = QPushButton("🧹   Yes - factory reset\n\nErases everything for a completely clean\nphone.  Uses CSC_OXM.")
        self.wipe.setObjectName("danger_choice")
        grp = QButtonGroup(self)
        for b in (self.keep, self.wipe):
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(96)
            grp.addButton(b)
            choices.addWidget(b)
        self.keep.setChecked(True)
        for b in (self.keep, self.wipe):
            b.toggled.connect(self._update_state)
        self.lay.addLayout(choices)

        self.lay.addWidget(banner(
            "<b>⚠️  Turn OFF Auto Blocker on your Samsung phone first.</b><br>"
            "Settings › Security and privacy › Auto Blocker › Off.  Auto Blocker protects against "
            "\"juice jacking\" by blocking commands and software updates over a USB cable, and that includes "
            "official, Samsung-signed firmware sent by BitFire. Turn it back on after the update.", "warn"))
        self.autoblocker = QCheckBox("Auto Blocker is turned OFF on my phone")
        self.autoblocker.toggled.connect(self._update_state)
        self.lay.addWidget(self.autoblocker)

        self.lay.addWidget(banner(
            "<b>🛡️  Knox stays 0x0.</b> BitFire flashes only official Samsung-signed firmware from "
            "MD5-verified packages, and never re-partitions or flashes custom images, so the bootloader "
            "accepts it as an official update. (No tool can reset a Knox bit that is already 0x1.)", "ok"))

        run_card, rl = card()
        self.steps = label(DOWNLOAD_MODE_STEPS, "muted", wrap=True)
        self.steps.setTextFormat(Qt.RichText)
        self.steps.hide()
        rl.addWidget(self.steps)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setFormat("Ready when you are")
        rl.addWidget(self.bar)
        r = QHBoxLayout()
        self.log_toggle = button("Show details", "link", self._toggle_log)
        r.addWidget(self.log_toggle)
        r.addStretch()
        self.cancel_btn = button("Cancel", "secondary", lambda: self.worker and self.worker.cancel.set())
        self.cancel_btn.setEnabled(False)
        r.addWidget(self.cancel_btn)
        self.flash_btn = button("🔥  Flash", "big", self.start_flash)
        self.flash_btn.setEnabled(False)
        r.addWidget(self.flash_btn)
        rl.addLayout(r)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(170)
        self.log.setFont(QFont("Menlo" if sys.platform == "darwin" else "Consolas", 10))
        self.log.hide()
        rl.addWidget(self.log)
        self.lay.addWidget(run_card)
        self.lay.addStretch()

    def _toggle_log(self):
        self.log.setVisible(not self.log.isVisible())
        self.log_toggle.setText("Hide details" if self.log.isVisible() else "Show details")

    # ---- loading
    def load(self, path: str, ask: bool = True):
        if not path:
            return
        try:
            self.pkg = package.FirmwarePackage.load(path)
        except (package.PackageError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        build = self.pkg.ap_build or "firmware"
        size = _gb(self.pkg.total_size)
        self.drop.set_loaded(os.path.basename(path), f"{build}  ·  {size}" if size else build)
        for comp, chip in self.chips.items():
            chip.setObjectName("chip_on" if comp in self.pkg.files else "chip_off")
            chip.setText(("✓ " if comp in self.pkg.files else "") + comp.replace("_", " "))
            restyle(chip)
        self._update_state()
        if ask:
            self.ask_reset()

    def ask_reset(self):
        if not self.pkg:
            return
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Question)
        box.setText("<b>Do you want a factory reset?</b>")
        box.setInformativeText("No - keeps your apps and data (flashes HOME_CSC).\n"
                               "Yes - erases everything for a clean install (flashes CSC_OXM).")
        keep = box.addButton("No, keep my data", QMessageBox.AcceptRole)
        wipe = box.addButton("Yes, factory reset", QMessageBox.DestructiveRole)
        box.setDefaultButton(keep)
        box.exec()
        if box.clickedButton() is wipe:
            self.wipe.setChecked(True)
        elif box.clickedButton() is keep:
            self.keep.setChecked(True)

    def _downgrade_problem(self) -> str | None:
        if not self.pkg or not self.pkg.ap_build:
            return None
        cur = self.state.current_build()
        if cur is None:
            return None
        try:
            new = versions.BuildVersion.parse(self.pkg.ap_build)
        except versions.VersionError:
            return None
        if new.raw != cur.raw and not new.is_newer_than(cur):
            return f"{new.raw} is older than the phone's {cur.raw}. BitFire does not downgrade."
        return None

    def _update_state(self):
        ok = False
        note = ""
        if self.pkg:
            try:
                self.pkg.plan(keep_data=self.keep.isChecked())
                ok = True
            except package.PackageError as e:
                note = f"<span style='color:#ff8a65'>⚠️  {e}</span>"
            prob = self._downgrade_problem()
            if prob:
                ok = False
                note = f"<span style='color:#ff8a65'>⚠️  {prob}</span>"
        self.pkg_note.setText(note)
        self.pkg_note.setVisible(bool(note))
        busy = bool(self.worker and self.worker.isRunning())
        self.flash_btn.setEnabled(ok and self.autoblocker.isChecked() and not busy)
        if self.pkg and not self.autoblocker.isChecked() and not busy:
            self.bar.setFormat("Confirm Auto Blocker is off to continue")
        elif ok and not busy:
            self.bar.setFormat("Ready to flash")

    def _append(self, line: str):
        self.log.appendPlainText(line)

    # ---- flashing
    def start_flash(self):
        keep = self.keep.isChecked()
        plan = self.pkg.plan(keep_data=keep)
        if keep:
            ok = QMessageBox.question(
                self, APP_NAME, "Flash this firmware and keep your data?\n\n"
                                "Back up anything important first - any update can go wrong.") == QMessageBox.Yes
        else:
            text, ok = QInputDialog.getText(
                self, APP_NAME, "Factory reset ERASES EVERYTHING on the phone (apps, photos, accounts).\n\n"
                                "Type ERASE to continue:")
            ok = ok and text.strip().upper() == "ERASE"
        if not ok:
            return
        self.log.clear()
        self.meter.reset()

        def job(w: Worker):
            odin.verify_packages(plan, w.log.emit, lambda d, t, l: w.progress.emit(d, t, l), w.cancel)
            w.log.emit("✓ All files are intact, official packages.")
            w.log.emit("Waiting for the phone in Download mode…")
            w.progress.emit(0, 0, "waiting")
            odin.wait_for_download_mode(w.cancel)
            w.log.emit("✓ Phone found in Download mode.")
            w.progress.emit(0, 0, "found")
            t = odin.UsbTransport()
            try:
                odin.flash(plan, t, w.log.emit, lambda d, tot, l: w.progress.emit(d, tot, f"Flashing {l}"), w.cancel)
            finally:
                t.close()
            return True

        self.worker = Worker(job)
        self.worker.log.connect(self._append)
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._finished)
        self.worker.failed.connect(self._failed)
        self.flash_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.worker.start()

    def _progress(self, done, total, stage):
        if stage == "waiting":
            self.steps.show()
            self.bar.setRange(0, 0)
            return
        if stage == "found":
            self.steps.hide()
            self.bar.setRange(0, 1000)
            self.meter.reset()
            return
        if stage != getattr(self, "_stage", None) and not stage.startswith("Flashing"):
            self.meter.reset()
        self._stage = stage
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(done * 1000 / total) if total else 0)
        extra = self.meter.text(done, total) if stage.startswith("Flashing") else ""
        self.bar.setFormat(f"{stage}  {done * 100 / max(total, 1):.1f}%" + (f"  ·  {extra}" if extra else ""))

    def _finished(self, _):
        self.cancel_btn.setEnabled(False)
        self.steps.hide()
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.bar.setFormat("Done 🎉  The phone is rebooting")
        self._update_state()
        QMessageBox.information(self, APP_NAME, "Flash complete - the phone is rebooting.\n\n"
                                                "The first boot after an update can take several minutes. "
                                                "You can turn Auto Blocker back on once it has started.")

    def _failed(self, msg):
        self.cancel_btn.setEnabled(False)
        self.steps.hide()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setFormat("Stopped")
        self._append(f"✗ {msg}")
        self._update_state()
        QMessageBox.critical(self, APP_NAME, msg)


# --------------------------------------------------------------------------- window

class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(56)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        icon.paint_flame(p, QRectF(6, 6, 44, 44))
        f = QFont(self.font())
        f.setPointSize(19)
        f.setBold(True)
        p.setFont(f)
        g = QLinearGradient(58, 0, 170, 0)
        g.setColorAt(0, QColor("#ffb020"))
        g.setColorAt(0.6, QColor("#ff6a2b"))
        g.setColorAt(1, QColor("#e8233a"))
        p.setPen(QPen(QBrush(g), 1))
        p.drawText(QRectF(58, 0, 200, 56), Qt.AlignVCenter | Qt.AlignLeft, "BitFire")
        p.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1080, 820)
        self.setMinimumSize(900, 640)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.state = PhoneState()

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 20, 16, 18)
        sl.setSpacing(6)
        sl.addWidget(Logo())
        sl.addWidget(label("Official firmware, straight\nfrom the manufacturer", "tiny"))
        sl.addSpacing(22)

        self.stack = QStackedWidget()
        self.device_page = DevicePage(self.state, self.settings)
        self.updates_page = UpdatesPage(self.state, self.settings)
        self.flash_page = FlashPage(self.state)
        self.nav: list[QPushButton] = []
        group = QButtonGroup(self)
        for i, (text, page) in enumerate([("📱   Device", self.device_page), ("⬇️   Updates", self.updates_page),
                                          ("🔥   Flash", self.flash_page)]):
            self.stack.addWidget(page)
            b = QPushButton(text)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self.go(idx))
            group.addButton(b)
            sl.addWidget(b)
            self.nav.append(b)
        self.nav[0].setChecked(True)
        sl.addStretch()
        sl.addWidget(label("Already have the firmware?\nGo straight to Flash.", "tiny"))
        sl.addSpacing(8)
        sl.addWidget(label(f"v{__version__}", "tiny"))

        root.addWidget(side)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.device_page.ready.connect(self._to_updates)
        self.updates_page.firmware_ready.connect(self._to_flash)

    def go(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self.nav[idx].setChecked(True)

    def _to_updates(self):
        self.updates_page.refresh_summary()
        self.go(1)
        self.updates_page.check()

    def _to_flash(self, zip_path: str):
        self.go(2)
        self.flash_page.load(zip_path, ask=True)


def main() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    app.setStyleSheet(STYLE + "QLabel#h2 { font-size: 17px; font-weight: 700; color: #fff; }")
    w = MainWindow()
    w.show()
    # Opening a .zip with BitFire (double-click / "Open with") goes straight to Flash.
    for arg in sys.argv[1:]:
        if os.path.isfile(arg):
            w.go(2)
            w.flash_page.load(arg, ask=True)
            break
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
