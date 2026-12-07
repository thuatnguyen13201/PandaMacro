"""Hệ màu, font và stylesheet sáng / tối của Việt Macro.

Bảng màu: xanh coban làm màu nhấn, nền trắng + xám xanh nhạt; đỏ chỉ dùng
cho trạng thái đang ghi để người dùng nhận ra ngay.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont

from utils.paths import resource_path

LIGHT = {
    "bg": "#EDF1F6",
    "surface": "#FFFFFF",
    "surface_alt": "#F5F7FA",
    "border": "#DCE2EA",
    "border_strong": "#C7D0DC",
    "text": "#18212F",
    "muted": "#5F6B7E",
    "faint": "#8C97A8",
    "primary": "#1D5FD9",
    "primary_hover": "#174FB8",
    "primary_soft": "#E2EBFB",
    "on_primary": "#FFFFFF",
    "rec": "#DC3237",
    "rec_soft": "#FCE8E8",
    "ok": "#178A52",
    "ok_soft": "#E3F4EA",
    "warn": "#B7790A",
    "warn_soft": "#FBF1DC",
    "selection": "#D9E6FC",
    "row_alt": "#FAFBFD",
    "playing": "#FFF1C9",
}

DARK = {
    "bg": "#0E131B",
    "surface": "#151C27",
    "surface_alt": "#1B2431",
    "border": "#263142",
    "border_strong": "#33405A",
    "text": "#E4E9F0",
    "muted": "#98A3B5",
    "faint": "#6B778B",
    "primary": "#4E8BFF",
    "primary_hover": "#6C9FFF",
    "primary_soft": "#1A2944",
    "on_primary": "#FFFFFF",
    "rec": "#FF5459",
    "rec_soft": "#3A1B20",
    "ok": "#3BC17E",
    "ok_soft": "#14301F",
    "warn": "#E6B13A",
    "warn_soft": "#33290F",
    "selection": "#1F3560",
    "row_alt": "#17202C",
    "playing": "#3D3417",
}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Arial"]


class _ThemeBus(QObject):
    changed = Signal()


bus = _ThemeBus()
_current = {"name": "light", "tokens": LIGHT}


def name() -> str:
    return _current["name"]


def tokens() -> dict:
    return _current["tokens"]


def color(key: str) -> QColor:
    return QColor(_current["tokens"][key])


def set_theme(theme_name: str) -> None:
    _current["name"] = "dark" if theme_name == "dark" else "light"
    _current["tokens"] = DARK if _current["name"] == "dark" else LIGHT
    bus.changed.emit()


def app_font(point_size: float = 10.0, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSizeF(point_size)
    f.setWeight(weight)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def stylesheet() -> str:
    t = tokens()
    check = resource_path("resources/check.svg").as_posix()
    chevron = resource_path("resources/chevron_down.svg").as_posix()
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t['text']}; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {t['bg']}; }}
#Root {{ background: {t['bg']}; border: 1px solid {t['border_strong']}; }}
#Root[maximized="true"] {{ border: none; }}
#TitleBar {{ background: {t['surface']}; border-bottom: 1px solid {t['border']}; }}
#AppTitle {{ font-size: 11pt; font-weight: 600; }}
#AppSubtitle {{ color: {t['faint']}; font-size: 9pt; }}

#ControlBar {{ background: {t['surface']}; border-bottom: 1px solid {t['border']}; }}
#OptionLabel {{ color: {t['muted']}; font-size: 9pt; }}
#VSep {{ background: {t['border']}; min-width: 1px; max-width: 1px; }}

#Panel {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 12px; }}
#PanelTitle {{ font-size: 11pt; font-weight: 600; }}
#Muted {{ color: {t['muted']}; }}
#Faint {{ color: {t['faint']}; font-size: 9pt; }}
#EmptyTitle {{ font-size: 12pt; font-weight: 600; color: {t['text']}; }}
#EmptyText {{ color: {t['muted']}; }}

QLineEdit#MacroName {{ font-size: 15pt; font-weight: 600; border: 1px solid transparent;
    border-radius: 8px; padding: 2px 6px; background: transparent; }}
QLineEdit#MacroName:hover {{ border-color: {t['border']}; }}
QLineEdit#MacroName:focus {{ border-color: {t['primary']}; background: {t['surface_alt']}; }}
QLineEdit#MacroName:disabled {{ color: {t['text']}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {t['surface']}; border: 1px solid {t['border_strong']}; border-radius: 8px;
    padding: 5px 8px; selection-background-color: {t['primary']}; selection-color: {t['on_primary']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {t['primary']}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {t['faint']}; background: {t['surface_alt']}; }}
QLineEdit#Search {{ background: {t['surface_alt']}; border-color: {t['border']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 12px; margin-right: 6px; }}
QComboBox QAbstractItemView {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 8px;
    selection-background-color: {t['primary_soft']}; selection-color: {t['text']}; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

QPushButton {{ background: {t['surface_alt']}; border: 1px solid {t['border']}; border-radius: 8px;
    padding: 6px 12px; color: {t['text']}; }}
QPushButton:hover {{ background: {t['primary_soft']}; border-color: {t['primary_soft']}; }}
QPushButton:pressed {{ background: {t['selection']}; }}
QPushButton:focus {{ border-color: {t['primary']}; }}
QPushButton:disabled {{ color: {t['faint']}; background: {t['surface_alt']}; border-color: {t['border']}; }}
QPushButton[kind="primary"] {{ background: {t['primary']}; color: {t['on_primary']}; border-color: {t['primary']}; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {t['primary_hover']}; }}
QPushButton[kind="danger"] {{ color: {t['rec']}; }}
QPushButton[kind="danger"]:hover {{ background: {t['rec_soft']}; border-color: {t['rec_soft']}; }}

QPushButton#Seg {{ border-radius: 0; padding: 5px 10px; min-width: 34px; background: {t['surface']};
    border: 1px solid {t['border_strong']}; margin-left: -1px; }}
QPushButton#Seg[pos="first"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; margin-left: 0; }}
QPushButton#Seg[pos="last"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
QPushButton#Seg:checked {{ background: {t['primary']}; color: {t['on_primary']}; border-color: {t['primary']}; font-weight: 600; }}
QPushButton#Seg:hover:!checked {{ background: {t['primary_soft']}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {t['border_strong']};
    background: {t['surface']}; }}
QCheckBox::indicator:hover {{ border-color: {t['primary']}; }}
QCheckBox::indicator:checked {{ background: {t['primary']}; border-color: {t['primary']};
    image: url({check}); }}
QRadioButton {{ spacing: 8px; font-weight: 600; }}
QRadioButton::indicator {{ width: 17px; height: 17px; border-radius: 9px; border: 2px solid {t['border_strong']};
    background: {t['surface']}; }}
QRadioButton::indicator:hover {{ border-color: {t['primary']}; }}
QRadioButton::indicator:checked {{ border: 5px solid {t['primary']}; background: {t['surface']}; }}

QListView {{ background: transparent; border: none; }}
QTableView {{ background: {t['surface']}; alternate-background-color: {t['row_alt']}; border: none;
    gridline-color: transparent; selection-background-color: {t['selection']}; selection-color: {t['text']}; }}
QTableView::item {{ padding: 0 6px; border: none; }}
QHeaderView {{ background: {t['surface']}; border: none; }}
QHeaderView::section {{ background: {t['surface']}; color: {t['muted']}; border: none;
    border-bottom: 1px solid {t['border']}; padding: 7px 6px; font-weight: 600; font-size: 9pt; }}
QTableCornerButton::section {{ background: {t['surface']}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border_strong']}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['faint']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border_strong']}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background: transparent; }}

#StatusBar {{ background: {t['surface']}; border-top: 1px solid {t['border']}; }}
#StatusBar[state="recording"] {{ background: {t['rec_soft']}; border-top: 2px solid {t['rec']}; }}
#StatusBar[state="paused"] {{ background: {t['warn_soft']}; border-top: 2px solid {t['warn']}; }}
#StatusBar[state="playing"] {{ background: {t['primary_soft']}; border-top: 2px solid {t['primary']}; }}
#StatusText {{ font-weight: 600; }}
#StatusBar[state="recording"] #StatusText {{ color: {t['rec']}; }}
#StatusBar[state="paused"] #StatusText {{ color: {t['warn']}; }}
#StatusBar[state="playing"] #StatusText {{ color: {t['primary']}; }}
#StatValue {{ font-weight: 600; }}

QProgressBar {{ background: {t['border']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {t['primary']}; border-radius: 3px; }}

QToolTip {{ background: {t['text']}; color: {t['surface']}; border: none; padding: 5px 8px; border-radius: 6px; }}
QMenu {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['primary_soft']}; }}
QMenu::item:disabled {{ color: {t['faint']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 5px 8px; }}

QTabWidget::pane {{ border: 1px solid {t['border']}; border-radius: 10px; background: {t['surface']}; top: -1px; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; margin-right: 2px; color: {t['muted']};
    border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {t['primary']}; border-bottom: 2px solid {t['primary']}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ color: {t['text']}; }}

QMessageBox {{ background: {t['surface']}; }}
QMessageBox QLabel {{ min-width: 320px; }}
#ErrorText {{ color: {t['rec']}; }}
"""
