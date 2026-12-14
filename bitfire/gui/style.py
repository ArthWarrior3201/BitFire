ACCENT = "#ff6a2b"
FIRE = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffa31a, stop:0.55 #ff6a2b, stop:1 #e8233a)"
FIRE_HOVER = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffb840, stop:0.55 #ff7f47, stop:1 #f03a4e)"

STYLE = f"""
* {{ font-size: 13px; outline: none; }}
QMainWindow, QWidget {{ background: #121317; color: #ececef; }}
QWidget#sidebar {{ background: #0c0d10; border-right: 1px solid #1f2127; }}
QWidget#page {{ background: #121317; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QLabel#h1 {{ font-size: 26px; font-weight: 700; color: #ffffff; }}
QLabel#sub {{ color: #8f929b; font-size: 14px; }}
QLabel#muted {{ color: #8f929b; }}
QLabel#tiny {{ color: #6c6f78; font-size: 11px; }}
QLabel#section {{ color: #8f929b; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}

QPushButton#nav {{ text-align: left; padding: 12px 14px; border-radius: 10px; color: #a3a6ae;
                   background: transparent; border: 1px solid transparent; font-size: 14px; font-weight: 600; }}
QPushButton#nav:hover {{ background: #17181d; color: #fff; }}
QPushButton#nav:checked {{ background: #1c1712; color: #fff; border: 1px solid #4a2b18; }}

QFrame#card {{ background: #191a1f; border: 1px solid #25272e; border-radius: 14px; }}
QFrame#hero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2a1a10, stop:1 #191a1f);
               border: 1px solid #4a2b18; border-radius: 16px; }}
QFrame#drop {{ background: #15161a; border: 2px dashed #3a3d46; border-radius: 16px; }}
QFrame#drop[hover="true"] {{ border-color: {ACCENT}; background: #1d1611; }}
QFrame#drop[loaded="true"] {{ border: 2px solid #3b2a20; border-style: solid; background: #17140f; }}

QLabel#banner_info {{ background: #161c26; border: 1px solid #243246; border-radius: 12px; padding: 12px 14px; color: #c3cfdf; }}
QLabel#banner_warn {{ background: #2a1c10; border: 1px solid #6e3f17; border-radius: 12px; padding: 12px 14px; color: #ffd9b8; }}
QLabel#banner_ok {{ background: #122119; border: 1px solid #1f4a33; border-radius: 12px; padding: 12px 14px; color: #bff0d2; }}
QLabel#chip {{ background: #1f2127; border: 1px solid #2d3038; border-radius: 9px; padding: 5px 10px; color: #c9cbd1; font-weight: 600; }}
QLabel#chip_on {{ background: #1d2a1f; border: 1px solid #2f5a37; border-radius: 9px; padding: 5px 10px; color: #a8f0b8; font-weight: 600; }}
QLabel#chip_off {{ background: #1a1b1f; border: 1px solid #25272e; border-radius: 9px; padding: 5px 10px; color: #5c5f68; font-weight: 600; }}

QLineEdit, QComboBox, QPlainTextEdit, QTreeWidget {{ background: #0e0f12; border: 1px solid #2a2c33; border-radius: 9px;
    padding: 8px 10px; selection-background-color: {ACCENT}; color: #ececef; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: #16171b; border: 1px solid #2a2c33; selection-background-color: #3a2416; padding: 4px; }}
QHeaderView::section {{ background: #16171b; color: #8f929b; border: none; padding: 8px; font-weight: 600; }}
QTreeWidget::item {{ padding: 9px 2px; }}
QTreeWidget::item:selected {{ background: #3a2416; color: #fff; }}

QPushButton {{ border-radius: 10px; padding: 10px 18px; font-weight: 700; }}
QPushButton#primary {{ background: {FIRE}; color: #fff; border: none; }}
QPushButton#primary:hover {{ background: {FIRE_HOVER}; }}
QPushButton#primary:disabled {{ background: #2e2622; color: #6f625b; }}
QPushButton#big {{ background: {FIRE}; color: #fff; border: none; font-size: 15px; padding: 14px 28px; border-radius: 12px; }}
QPushButton#big:hover {{ background: {FIRE_HOVER}; }}
QPushButton#big:disabled {{ background: #2e2622; color: #6f625b; }}
QPushButton#secondary {{ background: #1f2127; color: #ececef; border: 1px solid #30333b; }}
QPushButton#secondary:hover {{ border-color: {ACCENT}; }}
QPushButton#secondary:disabled {{ color: #5c5f68; }}
QPushButton#link {{ background: transparent; color: #ff9a62; border: none; padding: 4px 2px; font-weight: 600; }}
QPushButton#link:hover {{ color: #ffc09a; }}

QPushButton#choice {{ text-align: left; padding: 16px 18px; border-radius: 14px; background: #17181d;
                      border: 2px solid #272930; color: #d8dadf; font-size: 13px; font-weight: 500; }}
QPushButton#choice:hover {{ border-color: #4a4d57; }}
QPushButton#choice:checked {{ background: #1f1611; border: 2px solid {ACCENT}; color: #fff; }}
QPushButton#danger_choice {{ text-align: left; padding: 16px 18px; border-radius: 14px; background: #17181d;
                      border: 2px solid #272930; color: #d8dadf; font-size: 13px; font-weight: 500; }}
QPushButton#danger_choice:hover {{ border-color: #4a4d57; }}
QPushButton#danger_choice:checked {{ background: #22121a; border: 2px solid #e8233a; color: #fff; }}

QProgressBar {{ background: #0e0f12; border: 1px solid #25272e; border-radius: 8px; text-align: center; height: 26px;
                color: #fff; font-weight: 600; }}
QProgressBar::chunk {{ background: {FIRE}; border-radius: 7px; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; font-weight: 600; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid #5a5e68; background: #0e0f12; border-radius: 5px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #30333b; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QMessageBox {{ background: #16171b; }}
QMessageBox QLabel {{ color: #ececef; }}
QToolTip {{ background: #1f2127; color: #ececef; border: 1px solid #30333b; padding: 6px; }}
"""
