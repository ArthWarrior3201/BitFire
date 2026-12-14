ACCENT = "#ff6a2b"

STYLE = f"""
* {{ font-size: 13px; }}
QMainWindow, QWidget {{ background: #16171b; color: #e8e8ea; }}
QFrame#header {{ background: #1d1f24; border-bottom: 1px solid #2a2d34; padding: 10px 18px; }}
QLabel#logo {{ font-size: 20px; font-weight: 700; color: {ACCENT}; }}
QLabel#h1 {{ font-size: 20px; font-weight: 600; }}
QLabel#muted {{ color: #9a9ca4; }}
QLabel#banner_info {{ background: #1e2530; border: 1px solid #2c3a4f; border-radius: 8px; padding: 10px 12px; color: #c9d4e3; }}
QLabel#banner_warn {{ background: #332315; border: 1px solid #7a4a1f; border-radius: 8px; padding: 10px 12px; color: #ffd8b5; }}
QTabWidget::pane {{ border: none; padding: 16px; }}
QTabBar::tab {{ background: transparent; color: #9a9ca4; padding: 10px 22px; border-bottom: 2px solid transparent; font-weight: 600; }}
QTabBar::tab:selected {{ color: #fff; border-bottom: 2px solid {ACCENT}; }}
QGroupBox {{ border: 1px solid #2a2d34; border-radius: 10px; margin-top: 14px; padding: 14px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: #9a9ca4; }}
QLineEdit, QComboBox, QPlainTextEdit, QTreeWidget {{ background: #0f1013; border: 1px solid #2a2d34; border-radius: 6px; padding: 6px 8px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QHeaderView::section {{ background: #1d1f24; color: #9a9ca4; border: none; padding: 6px; }}
QTreeWidget::item {{ padding: 6px 2px; }}
QTreeWidget::item:selected {{ background: #3a2416; color: #fff; }}
QPushButton {{ border-radius: 6px; padding: 8px 16px; font-weight: 600; }}
QPushButton#primary {{ background: {ACCENT}; color: #fff; border: none; }}
QPushButton#primary:hover {{ background: #ff7f47; }}
QPushButton#primary:disabled {{ background: #4a3328; color: #8d7a70; }}
QPushButton#secondary {{ background: #24262c; color: #e8e8ea; border: 1px solid #353841; }}
QPushButton#secondary:hover {{ border-color: {ACCENT}; }}
QPushButton#secondary:disabled {{ color: #66686f; }}
QProgressBar {{ background: #0f1013; border: 1px solid #2a2d34; border-radius: 6px; text-align: center; height: 22px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QCheckBox, QRadioButton {{ spacing: 8px; padding: 3px 0; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid #5a5e68; background: #0f1013; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #353841; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""
