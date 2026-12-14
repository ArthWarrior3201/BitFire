"""BitFire desktop app (PySide6) - macOS & Windows."""

from __future__ import annotations

import os
import sys
import threading
import traceback

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea, QTabWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__
from ..samsung import device, fus, odin, package, versions
from .style import STYLE

MANUFACTURERS = [
    ("Samsung", None),
    ("Google Pixel", "Google publishes factory images, but flashing them needs an unlocked bootloader. Not supported yet."),
    ("Motorola", "Motorola has no public firmware server. Not supported."),
    ("OnePlus / OPPO", "No public firmware server with per-device verification. Not supported yet."),
    ("Xiaomi", "Xiaomi's tools need a Mi account authorisation. Not supported yet."),
]

DOWNLOAD_MODE_HELP = (
    "<b>Put the phone in Download mode:</b><ol>"
    "<li>Turn the phone <b>off</b> and unplug it.</li>"
    "<li>Hold <b>Volume Up + Volume Down</b> together and plug the USB cable into this computer.</li>"
    "<li>When the blue warning screen appears, press <b>Volume Up</b> to continue.</li></ol>"
    "BitFire will start flashing as soon as it sees the phone."
)


# --------------------------------------------------------------------------- worker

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
            result = self.fn(self, *self.args)
            self.done.emit(result)
        except Exception as e:  # noqa: BLE001 - surfaced to the user
            if not isinstance(e, (fus.FUSError, fus.Cancelled, device.DeviceError, versions.VersionError,
                                  package.PackageError, odin.OdinError)):
                traceback.print_exc()
            self.failed.emit(str(e) or e.__class__.__name__)


def _gb(n: int | None) -> str:
    return f"{n / 1e9:.2f} GB" if n else ""


def _banner(html: str, kind: str = "info") -> QLabel:
    lab = QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.RichText)
    lab.setObjectName(f"banner_{kind}")
    lab.setOpenExternalLinks(True)
    return lab


# --------------------------------------------------------------------------- state

class PhoneState:
    def __init__(self):
        self.manufacturer = "Samsung"
        self.model = ""
        self.csc = ""
        self.device_id = ""
        self.current = ""      # full or PDA-only firmware string
        self.firmware_folder = ""

    def current_build(self) -> versions.BuildVersion | None:
        try:
            return versions.FirmwareVersion.parse(self.current).build
        except versions.VersionError:
            return None


# --------------------------------------------------------------------------- tabs

class DeviceTab(QWidget):
    ready = Signal()

    def __init__(self, state: PhoneState):
        super().__init__()
        self.state = state
        self.worker: Worker | None = None
        lay = QVBoxLayout(self)
        lay.setSpacing(14)

        title = QLabel("Your phone")
        title.setObjectName("h1")
        lay.addWidget(title)

        form_box = QGroupBox()
        form = QFormLayout(form_box)
        form.setLabelAlignment(Qt.AlignRight)

        self.maker = QComboBox()
        model = QStandardItemModel()
        for name, reason in MANUFACTURERS:
            it = QStandardItem(name if reason is None else f"{name}  (not supported)")
            it.setData(reason)
            it.setEnabled(reason is None)
            if reason:
                it.setToolTip(reason)
            model.appendRow(it)
        self.maker.setModel(model)
        form.addRow("Manufacturer", self.maker)

        self.model = QLineEdit()
        self.model.setPlaceholderText("e.g. SM-S928B  (Settings › About phone › Model number)")
        form.addRow("Model number", self.model)

        self.csc = QLineEdit()
        self.csc.setPlaceholderText("e.g. EUX, XAA, INS, BTU  (filled in automatically over USB)")
        self.csc.setMaxLength(3)
        form.addRow("CSC region", self.csc)

        self.imei = QLineEdit()
        self.imei.setPlaceholderText("15 digits - dial *#06# (Wi-Fi-only models: serial number)")
        form.addRow("IMEI", self.imei)

        self.current = QLineEdit()
        self.current.setPlaceholderText("e.g. S928BXXU3AXK1  (Settings › About phone › Software information › Build number)")
        form.addRow("Installed firmware", self.current)
        lay.addWidget(form_box)

        row = QHBoxLayout()
        self.read_btn = QPushButton("⚡  Read from phone over USB")
        self.read_btn.setObjectName("secondary")
        self.read_btn.clicked.connect(self.read_usb)
        row.addWidget(self.read_btn)
        row.addStretch()
        self.next_btn = QPushButton("Find updates  →")
        self.next_btn.setObjectName("primary")
        self.next_btn.clicked.connect(self.submit)
        row.addWidget(self.next_btn)
        lay.addLayout(row)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        lay.addWidget(_banner(
            "<b>Why the IMEI?</b> Samsung's update server only hands out firmware for a real phone, "
            "identified by model + region + IMEI. Samsung does not give out a phone's IMEI from its "
            "model number, so BitFire reads it from your phone over USB (phone on, unlocked, "
            "<b>Auto Blocker off</b>), or you type it in. Dial <b>*#06#</b> to see it. "
            "It is sent only to Samsung."))
        lay.addStretch()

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
        self.csc.setText(info.csc)
        self.imei.setText(info.device_id)
        self.current.setText(info.firmware)
        self.status.setText(f"✓ Read {info.model} on {info.port}")

    def _usb_failed(self, msg: str):
        self.read_btn.setEnabled(True)
        self.status.setText("")
        QMessageBox.warning(self, APP_NAME, msg)

    def submit(self):
        try:
            model = versions.normalize_model(self.model.text())
            self.model.setText(model)
            csc = self.csc.text().strip().upper()
            if len(csc) != 3 or not csc.isalnum():
                raise versions.VersionError("Enter the 3-letter CSC region (e.g. EUX). Reading the phone over USB fills it in.")
            dev_id = fus.validate_device_id(self.imei.text())
            current = self.current.text().strip().upper()
            versions.FirmwareVersion.parse(current).build  # validates
        except (versions.VersionError, fus.FUSError) as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        self.state.model, self.state.csc, self.state.device_id, self.state.current = model, csc, dev_id, current
        self.ready.emit()


class UpdatesTab(QWidget):
    firmware_ready = Signal(str)

    def __init__(self, state: PhoneState, settings: QSettings):
        super().__init__()
        self.state = state
        self.settings = settings
        self.worker: Worker | None = None
        self.candidates: list[versions.UpdateCandidate] = []
        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        title = QLabel("Official updates")
        title.setObjectName("h1")
        lay.addWidget(title)
        self.summary = QLabel("Fill in the Device tab first.")
        self.summary.setObjectName("muted")
        lay.addWidget(self.summary)

        lay.addWidget(_banner(
            "Only firmware <b>newer</b> than what is on your phone is listed - never a downgrade, and "
            "never a lower bootloader revision. Files come directly from Samsung's servers. "
            "Samsung usually keeps only the newest build downloadable; older ones show as "
            "<i>no longer served</i>."))

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Build", "Android / One UI", "Released", "Size", "Status"])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 190)
        self.tree.itemSelectionChanged.connect(self._sel_changed)
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        self.check_btn = QPushButton("Check for updates")
        self.check_btn.setObjectName("secondary")
        self.check_btn.clicked.connect(self.check)
        row.addWidget(self.check_btn)
        row.addStretch()
        self.folder_btn = QPushButton("Save to…")
        self.folder_btn.setObjectName("secondary")
        self.folder_btn.clicked.connect(self.pick_folder)
        row.addWidget(self.folder_btn)
        self.dl_btn = QPushButton("⬇  Download")
        self.dl_btn.setObjectName("primary")
        self.dl_btn.setEnabled(False)
        self.dl_btn.clicked.connect(self.download)
        row.addWidget(self.dl_btn)
        self.stop_btn = QPushButton("Pause")
        self.stop_btn.setObjectName("secondary")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self.worker and self.worker.cancel.set())
        row.addWidget(self.stop_btn)
        lay.addLayout(row)

        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        lay.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

    @property
    def out_dir(self) -> str:
        default = os.path.join(os.path.expanduser("~"), "Downloads", "BitFire")
        return self.settings.value("download_dir", default)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Save firmware to", self.out_dir)
        if d:
            self.settings.setValue("download_dir", d)
            self.status.setText(f"Firmware will be saved in {d}")

    def refresh_summary(self):
        s = self.state
        self.summary.setText(f"{s.model}  ·  {s.csc}  ·  installed: {s.current.split('/')[0]}")

    def _busy(self, busy: bool):
        self.check_btn.setEnabled(not busy)
        self.dl_btn.setEnabled(not busy and self._selected() is not None)
        self.stop_btn.setEnabled(busy)
        self.folder_btn.setEnabled(not busy)

    def _selected(self) -> versions.UpdateCandidate | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        return self.candidates[self.tree.indexOfTopLevelItem(items[0])]

    def _sel_changed(self):
        c = self._selected()
        self.dl_btn.setEnabled(c is not None and c.available is not False and
                               not (self.worker and self.worker.isRunning()))

    def check(self):
        self.refresh_summary()
        s = self.state
        self.tree.clear()
        self.status.setText("Asking Samsung for the firmware list…")
        self.bar.setRange(0, 0)
        self._busy(True)

        def job(w: Worker):
            xml = versions.fetch_version_xml(s.model, s.csc)
            cands = versions.list_upgrades(s.current, xml)
            if not cands:
                return cands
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
            self.status.setText("✓ You're up to date - Samsung has nothing newer for this phone.")
            self._busy(False)
            return
        for c in cands:
            b = c.version.build
            status = ("Latest · ready" if c.is_latest else "Ready") if c.available else (
                "No longer served" if c.available is False else "Not checked")
            it = QTreeWidgetItem([c.version.pda, c.os_label, b.date_label, _gb(c.size_bytes), status])
            if c.note:
                it.setToolTip(4, c.note)
            if c.available is False:
                for col in range(5):
                    it.setForeground(col, Qt.gray)
            self.tree.addTopLevelItem(it)
        first = next((i for i, c in enumerate(cands) if c.available), None)
        if first is not None:
            self.tree.setCurrentItem(self.tree.topLevelItem(first))
        self.status.setText(f"{len(cands)} newer build(s) found. Select one and press Download.")
        self._busy(False)

    def _failed(self, msg):
        self.bar.setRange(0, 100)
        self._busy(False)
        self.status.setText(f"⚠ {msg}")

    def download(self):
        c = self._selected()
        if c is None:
            return
        s = self.state
        out = self.out_dir
        os.makedirs(out, exist_ok=True)
        self._busy(True)
        self.bar.setRange(0, 100)

        def job(w: Worker):
            client = fus.FUSClient()
            info = client.binary_inform(c.version, s.model, s.csc, s.device_id)
            enc = os.path.join(out, info.filename)
            folder = os.path.join(out, f"{s.model}_{s.csc}_{info.version.split('/')[0]}")
            w.log.emit(f"Downloading {info.filename} from Samsung…")
            client.download(info, enc, lambda d, t: w.progress.emit(d, t, "Downloading"), w.cancel)
            zip_path = enc.rsplit(".", 1)[0]
            w.log.emit("Decrypting…")
            fus.decrypt_file(enc, zip_path, info.decryption_key,
                             lambda d, t: w.progress.emit(d, t, "Decrypting"), w.cancel)
            w.log.emit("Unpacking…")
            package.extract_firmware_zip(zip_path, folder,
                                         lambda d, t: w.progress.emit(d, t, "Unpacking"), w.cancel)
            os.remove(zip_path)
            os.remove(enc)
            return folder

        self.worker = Worker(job)
        self.worker.progress.connect(self._progress)
        self.worker.log.connect(self.status.setText)
        self.worker.done.connect(self._downloaded)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _progress(self, done, total, label):
        pct = int(done * 100 / total) if total else 0
        self.bar.setValue(pct)
        self.bar.setFormat(f"{label}  {pct}%  ({done / 1e9:.2f} / {total / 1e9:.2f} GB)")

    def _downloaded(self, folder):
        self._busy(False)
        self.bar.setValue(100)
        self.bar.setFormat("Done")
        self.status.setText(f"✓ Firmware saved to {folder}")
        self.firmware_ready.emit(folder)


class FlashTab(QWidget):
    def __init__(self, state: PhoneState):
        super().__init__()
        self.state = state
        self.worker: Worker | None = None
        self.pkg: package.FirmwarePackage | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        lay = QVBoxLayout(body)
        lay.setSpacing(12)

        title = QLabel("Flash")
        title.setObjectName("h1")
        lay.addWidget(title)

        lay.addWidget(_banner(
            "<b>⚠ Samsung phones: turn OFF Auto Blocker before flashing.</b><br>"
            "Settings › Security and privacy › Auto Blocker › Off.<br>"
            "Auto Blocker protects against \"juice jacking\" by blocking commands and software "
            "updates over a USB cable - that includes BitFire, even though the firmware is "
            "official and Samsung-signed. Turn it back on after the update.", "warn"))
        self.autoblocker = QCheckBox("Auto Blocker is turned OFF on my phone")
        self.autoblocker.toggled.connect(self._update_state)
        lay.addWidget(self.autoblocker)

        files_box = QGroupBox("Firmware")
        fl = QVBoxLayout(files_box)
        frow = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        self.folder.setPlaceholderText("Choose the folder BitFire downloaded (or BL/AP/CP/CSC files)")
        frow.addWidget(self.folder, 1)
        b1 = QPushButton("Choose folder…")
        b1.setObjectName("secondary")
        b1.clicked.connect(self.pick_folder)
        frow.addWidget(b1)
        b2 = QPushButton("Choose files…")
        b2.setObjectName("secondary")
        b2.clicked.connect(self.pick_files)
        frow.addWidget(b2)
        fl.addLayout(frow)
        self.files_label = QLabel("")
        self.files_label.setTextFormat(Qt.RichText)
        fl.addWidget(self.files_label)
        lay.addWidget(files_box)

        mode_box = QGroupBox("Your data")
        ml = QVBoxLayout(mode_box)
        self.keep = QRadioButton("Keep my apps and data  - flashes HOME_CSC")
        self.erase = QRadioButton("Erase everything (factory reset)  - flashes CSC")
        self.keep.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.keep)
        grp.addButton(self.erase)
        for r in (self.keep, self.erase):
            r.toggled.connect(self._update_state)
            ml.addWidget(r)
        lay.addWidget(mode_box)

        lay.addWidget(_banner(
            "<b>Knox stays 0x0.</b> BitFire flashes only official Samsung-signed firmware from "
            "MD5-verified packages, and never re-partitions or flashes custom images, so the "
            "bootloader accepts it as an official update and the Knox warranty bit is not tripped. "
            "(No tool can reset a Knox bit that is already 0x1.)"))

        row = QHBoxLayout()
        row.addStretch()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(lambda: self.worker and self.worker.cancel.set())
        row.addWidget(self.cancel_btn)
        self.flash_btn = QPushButton("🔥  Flash")
        self.flash_btn.setObjectName("primary")
        self.flash_btn.setEnabled(False)
        self.flash_btn.clicked.connect(self.start_flash)
        row.addWidget(self.flash_btn)
        lay.addLayout(row)

        self.bar = QProgressBar()
        lay.addWidget(self.bar)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(180)
        self.log.setFont(QFont("Menlo" if sys.platform == "darwin" else "Consolas", 10))
        lay.addWidget(self.log, 1)

    def set_folder(self, folder: str):
        self.folder.setText(folder)
        try:
            self.pkg = package.FirmwarePackage.from_folder(folder)
        except OSError as e:
            self.pkg = None
            QMessageBox.warning(self, APP_NAME, str(e))
        self._update_state()

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Firmware folder", self.folder.text() or os.path.expanduser("~"))
        if d:
            self.set_folder(d)

    def pick_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Firmware files", self.folder.text() or os.path.expanduser("~"),
                                                "Samsung firmware (*.tar.md5 *.tar)")
        if not files:
            return
        try:
            self.pkg = package.FirmwarePackage.from_files(files)
            self.folder.setText(os.path.dirname(files[0]))
        except package.PackageError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
        self._update_state()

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
        if new.raw == cur.raw:
            return None  # same version re-install is allowed
        if not new.is_newer_than(cur):
            return (f"{new.raw} is older than the firmware on the phone ({cur.raw}). "
                    "BitFire does not downgrade.")
        return None

    def _update_state(self):
        lines = []
        plan_ok = False
        if self.pkg:
            for comp in ("BL", "AP", "CP", "CSC", "HOME_CSC"):
                p = self.pkg.files.get(comp)
                mark = "✓" if p else "–"
                lines.append(f"<b>{comp:9}</b> {mark} {os.path.basename(p) if p else '<i>not found</i>'}")
            try:
                self.pkg.plan(keep_data=self.keep.isChecked())
                plan_ok = True
            except package.PackageError as e:
                lines.append(f"<span style='color:#ff8a65'>⚠ {e}</span>")
            prob = self._downgrade_problem()
            if prob:
                plan_ok = False
                lines.append(f"<span style='color:#ff8a65'>⚠ {prob}</span>")
        self.files_label.setText("<br>".join(lines))
        busy = bool(self.worker and self.worker.isRunning())
        self.flash_btn.setEnabled(plan_ok and self.autoblocker.isChecked() and not busy)

    def _append(self, line: str):
        self.log.appendPlainText(line)

    def start_flash(self):
        keep = self.keep.isChecked()
        plan = self.pkg.plan(keep_data=keep)
        if keep:
            ok = QMessageBox.question(
                self, APP_NAME,
                "Flash this firmware and keep your data (HOME_CSC)?\n\n"
                "Back up anything important first - any update can go wrong.") == QMessageBox.Yes
        else:
            text, ok = QInputDialog.getText(
                self, APP_NAME, "This will ERASE EVERYTHING on the phone (apps, photos, accounts).\n"
                                "Type ERASE to continue:")
            ok = ok and text.strip().upper() == "ERASE"
        if not ok:
            return
        self.log.clear()
        self._append(DOWNLOAD_MODE_HELP.replace("<b>", "").replace("</b>", "").replace("<ol>", "\n")
                     .replace("<li>", "  • ").replace("</li>", "\n").replace("</ol>", ""))

        def job(w: Worker):
            odin.verify_packages(plan, w.log.emit, lambda d, t, l: w.progress.emit(d, t, l), w.cancel)
            w.log.emit("✓ All files are intact official packages.")
            w.log.emit("Waiting for the phone in Download mode…")
            w.progress.emit(0, 0, "Waiting for Download mode")
            odin.wait_for_download_mode(w.cancel)
            w.log.emit("✓ Phone found in Download mode.")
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
        QMessageBox.information(self, APP_NAME, DOWNLOAD_MODE_HELP)

    def _progress(self, done, total, label):
        if not total:
            self.bar.setRange(0, 0)
            self.bar.setFormat(label)
            return
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(done * 1000 / total))
        self.bar.setFormat(f"{label}  {done * 100 / total:.1f}%")

    def _finished(self, _):
        self.cancel_btn.setEnabled(False)
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("Done")
        self._update_state()
        QMessageBox.information(self, APP_NAME, "Flash complete. The phone is rebooting.\n\n"
                                                "You can turn Auto Blocker back on once it has started.")

    def _failed(self, msg):
        self.cancel_btn.setEnabled(False)
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.bar.setFormat("Failed")
        self._append(f"✗ {msg}")
        self._update_state()
        QMessageBox.critical(self, APP_NAME, msg)


# --------------------------------------------------------------------------- window

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(980, 860)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.state = PhoneState()

        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        logo = QLabel("🔥 BitFire")
        logo.setObjectName("logo")
        hl.addWidget(logo)
        hl.addStretch()
        tag = QLabel("Official firmware, straight from the manufacturer")
        tag.setObjectName("muted")
        hl.addWidget(tag)
        outer.addWidget(header)

        self.tabs = QTabWidget()
        self.device_tab = DeviceTab(self.state)
        self.updates_tab = UpdatesTab(self.state, self.settings)
        self.flash_tab = FlashTab(self.state)
        self.tabs.addTab(self.device_tab, "1  Device")
        self.tabs.addTab(self.updates_tab, "2  Updates")
        self.tabs.addTab(self.flash_tab, "3  Flash")
        outer.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        self.device_tab.ready.connect(self._go_updates)
        self.updates_tab.firmware_ready.connect(self._go_flash)

    def _go_updates(self):
        self.updates_tab.refresh_summary()
        self.tabs.setCurrentWidget(self.updates_tab)
        self.updates_tab.check()

    def _go_flash(self, folder):
        self.flash_tab.set_folder(folder)
        if QMessageBox.question(self, APP_NAME, "Firmware downloaded. Go to the Flash tab now?") == QMessageBox.Yes:
            self.tabs.setCurrentWidget(self.flash_tab)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
