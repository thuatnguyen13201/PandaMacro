"""Bảng bên trái: danh sách macro đã lưu (tên, ngày tạo, số thao tác)."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QModelIndex, QRectF, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QMenu,
                               QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from macro.model import Macro, format_duration
from ui import theme
from ui.icons import make_icon
from ui.widgets import IconButton
from utils.keynames import hotkey_text

ROLE_ID = Qt.UserRole + 1
ROLE_NAME = Qt.UserRole + 2
ROLE_DATE = Qt.UserRole + 3
ROLE_COUNT = Qt.UserRole + 4
ROLE_DURATION = Qt.UserRole + 5
ROLE_APPS = Qt.UserRole + 6
ROLE_HOTKEY = Qt.UserRole + 7


def _fmt_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


class MacroDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:
        return QSize(200, 62)

    def paint(self, p: QPainter, option, index: QModelIndex) -> None:
        t = theme.tokens()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(6, 3, -6, -3)
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        if selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["primary_soft"]))
            p.drawRoundedRect(r, 9, 9)
            p.setBrush(QColor(t["primary"]))
            p.drawRoundedRect(QRectF(r.x(), r.y() + 12, 3.5, r.height() - 24), 2, 2)
        elif hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["surface_alt"]))
            p.drawRoundedRect(r, 9, 9)

        name = index.data(ROLE_NAME) or ""
        date = _fmt_date(index.data(ROLE_DATE) or "")
        count = int(index.data(ROLE_COUNT) or 0)
        dur = index.data(ROLE_DURATION) or 0.0
        apps = index.data(ROLE_APPS) or ""
        hk = index.data(ROLE_HOTKEY) or ""

        name_font = theme.app_font(10.5, QFont.DemiBold)
        small = theme.app_font(9)
        left = r.x() + 16
        p.setFont(name_font)
        p.setPen(QColor(t["text"]))
        fm = QFontMetrics(name_font)
        chip_text = f"{count:,} thao tác".replace(",", ".")
        sfm = QFontMetrics(small)
        chip_w = sfm.horizontalAdvance(chip_text) + 14
        name_rect = QRectF(left, r.y() + 9, r.width() - 32 - chip_w, 22)
        p.drawText(name_rect, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(name, Qt.ElideRight, int(name_rect.width())))

        chip = QRectF(r.right() - chip_w - 10, r.y() + 10, chip_w, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["surface"] if selected else t["surface_alt"]))
        p.drawRoundedRect(chip, 6, 6)
        p.setFont(small)
        p.setPen(QColor(t["primary"] if count else t["faint"]))
        p.drawText(chip, Qt.AlignCenter, chip_text)

        p.setPen(QColor(t["muted"]))
        parts = []
        if hk:
            parts.append(f"[{hk}]")
        if apps:
            parts.append(apps)
        else:
            parts.append(date)
        parts.append(format_duration(dur))
        sub = "   •   ".join(parts)
        sub_rect = QRectF(left, r.y() + 31, r.width() - 32, 18)
        p.drawText(sub_rect, Qt.AlignLeft | Qt.AlignVCenter, sfm.elidedText(sub, Qt.ElideRight, int(sub_rect.width())))
        p.restore()


class MacroListPanel(QFrame):
    selected = Signal(str)        # id macro
    new_requested = Signal()
    import_requested = Signal()
    rename_requested = Signal(str)
    hotkey_requested = Signal(str)
    duplicate_requested = Signal(str)
    export_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 12, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 0, 0)
        title = QLabel("Macro đã lưu")
        title.setObjectName("PanelTitle")
        self.count_label = QLabel("")
        self.count_label.setObjectName("Faint")
        head.addWidget(title)
        head.addWidget(self.count_label)
        head.addStretch(1)
        self.btn_new = IconButton("plus", "Tạo macro mới")
        self.btn_import = IconButton("import", "Nhập macro từ file")
        head.addWidget(self.btn_new)
        head.addWidget(self.btn_import)
        lay.addLayout(head)

        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Tìm theo tên macro")
        self.search.setClearButtonEnabled(True)
        self._search_action = self.search.addAction(make_icon("search", theme.color("faint"), 16), QLineEdit.LeadingPosition)
        lay.addWidget(self.search)

        self.model = QStandardItemModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterRole(ROLE_NAME)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)

        self.view = QListView()
        self.view.setModel(self.proxy)
        self.view.setItemDelegate(MacroDelegate(self.view))
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setUniformItemSizes(True)
        self.view.setMouseTracking(True)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.selectionModel().currentChanged.connect(self._on_current)

        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(1)
        et = QLabel("Chưa có macro nào")
        et.setObjectName("EmptyTitle")
        et.setAlignment(Qt.AlignCenter)
        ed = QLabel("Nhấn Ghi hoặc phím F6, thao tác như bình thường, rồi nhấn F8 để dừng. "
                    "Macro sẽ được lưu tự động tại đây.")
        ed.setObjectName("EmptyText")
        ed.setWordWrap(True)
        ed.setAlignment(Qt.AlignCenter)
        self.empty_text = ed
        el.addWidget(et)
        el.addWidget(ed)
        el.addStretch(2)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.view)
        self.stack.addWidget(empty)
        lay.addWidget(self.stack, 1)

        tools = QHBoxLayout()
        tools.setContentsMargins(4, 0, 4, 0)
        self.btn_rename = IconButton("edit", "Đổi tên macro")
        self.btn_hotkey = IconButton("keyboard", "Gán phím tắt riêng cho macro")
        self.btn_dup = IconButton("copy", "Nhân bản macro")
        self.btn_export = IconButton("export", "Xuất macro ra file")
        self.btn_delete = IconButton("trash", "Xóa macro")
        for b in (self.btn_rename, self.btn_hotkey, self.btn_dup, self.btn_export):
            tools.addWidget(b)
        tools.addStretch(1)
        tools.addWidget(self.btn_delete)
        lay.addLayout(tools)

        self.btn_new.clicked.connect(self.new_requested)
        self.btn_import.clicked.connect(self.import_requested)
        self.btn_rename.clicked.connect(lambda: self._emit_current(self.rename_requested))
        self.btn_hotkey.clicked.connect(lambda: self._emit_current(self.hotkey_requested))
        self.btn_dup.clicked.connect(lambda: self._emit_current(self.duplicate_requested))
        self.btn_export.clicked.connect(lambda: self._emit_current(self.export_requested))
        self.btn_delete.clicked.connect(lambda: self._emit_current(self.delete_requested))
        theme.bus.changed.connect(self._retheme)
        self._update_tools()

    def _retheme(self):
        self._search_action.setIcon(make_icon("search", theme.color("faint"), 16))
        self.view.viewport().update()

    # -- dữ liệu ------------------------------------------------------------------
    def set_macros(self, macros: list[Macro], select_id: str | None = None) -> None:
        current = select_id or self.current_id()
        self.view.selectionModel().blockSignals(True)
        self.model.clear()
        for m in macros:
            item = QStandardItem()
            item.setEditable(False)
            self._fill(item, m)
            self.model.appendRow(item)
        self.view.selectionModel().blockSignals(False)
        self.count_label.setText(f"{len(macros)}" if macros else "")
        self.stack.setCurrentIndex(0 if macros else 1)
        if current:
            self.select(current, emit=True)
        self._update_tools()

    @staticmethod
    def _fill(item: QStandardItem, m: Macro) -> None:
        item.setData(m.id, ROLE_ID)
        item.setData(m.name, ROLE_NAME)
        item.setData(m.created, ROLE_DATE)
        item.setData(m.count, ROLE_COUNT)
        item.setData(m.duration_ms, ROLE_DURATION)
        apps_text = ", ".join(m.apps[:2]) + (f" +{len(m.apps) - 2}" if len(m.apps) > 2 else "")
        item.setData(apps_text, ROLE_APPS)
        hk_txt = hotkey_text(m.hotkey[0], m.hotkey[1]) if (len(m.hotkey) == 2 and m.hotkey[1]) else ""
        item.setData(hk_txt, ROLE_HOTKEY)
        item.setData(m.name, Qt.DisplayRole)
        tip_parts = [m.name]
        if hk_txt:
            tip_parts.append(f"Phím tắt nhanh: {hk_txt}")
        if m.apps:
            tip_parts.append(f"Ứng dụng: {', '.join(m.apps)}")
        item.setToolTip("\n".join(tip_parts))

    def update_macro(self, m: Macro) -> None:
        for row in range(self.model.rowCount()):
            item = self.model.item(row)
            if item.data(ROLE_ID) == m.id:
                self._fill(item, m)
                return

    def current_id(self) -> str | None:
        idx = self.view.currentIndex()
        return idx.data(ROLE_ID) if idx.isValid() else None

    def select(self, macro_id: str, emit: bool = True) -> None:
        for row in range(self.proxy.rowCount()):
            idx = self.proxy.index(row, 0)
            if idx.data(ROLE_ID) == macro_id:
                if not emit:
                    self.view.selectionModel().blockSignals(True)
                self.view.setCurrentIndex(idx)
                self.view.scrollTo(idx)
                if not emit:
                    self.view.selectionModel().blockSignals(False)
                elif self.view.currentIndex() == idx:
                    self.selected.emit(macro_id)
                self._update_tools()
                return

    def clear_selection(self) -> None:
        self.view.selectionModel().blockSignals(True)
        self.view.clearSelection()
        self.view.setCurrentIndex(QModelIndex())
        self.view.selectionModel().blockSignals(False)
        self._update_tools()

    def _on_current(self, cur: QModelIndex, _prev) -> None:
        self._update_tools()
        if cur.isValid():
            self.selected.emit(cur.data(ROLE_ID))

    def _update_tools(self) -> None:
        has = self.current_id() is not None and self.isEnabled()
        for b in (self.btn_rename, self.btn_hotkey, self.btn_dup, self.btn_export, self.btn_delete):
            b.setEnabled(has)

    def set_locked(self, locked: bool) -> None:
        """Khóa thao tác quản lý khi đang ghi / đang phát."""
        for wdg in (self.view, self.btn_new, self.btn_import, self.search):
            wdg.setEnabled(not locked)
        for b in (self.btn_rename, self.btn_hotkey, self.btn_dup, self.btn_export, self.btn_delete):
            b.setEnabled(not locked and self.current_id() is not None)

    def _emit_current(self, signal) -> None:
        mid = self.current_id()
        if mid:
            signal.emit(mid)

    def _context_menu(self, pos) -> None:
        idx = self.view.indexAt(pos)
        if not idx.isValid():
            return
        self.view.setCurrentIndex(idx)
        mid = idx.data(ROLE_ID)
        menu = QMenu(self)
        t = theme.color("muted")
        menu.addAction(make_icon("edit", t, 16), "Đổi tên", lambda: self.rename_requested.emit(mid))
        menu.addAction(make_icon("keyboard", t, 16), "Gán phím tắt riêng…", lambda: self.hotkey_requested.emit(mid))
        menu.addAction(make_icon("copy", t, 16), "Nhân bản", lambda: self.duplicate_requested.emit(mid))
        menu.addAction(make_icon("export", t, 16), "Xuất ra file…", lambda: self.export_requested.emit(mid))
        menu.addSeparator()
        menu.addAction(make_icon("trash", theme.color("rec"), 16), "Xóa", lambda: self.delete_requested.emit(mid))
        menu.exec(self.view.viewport().mapToGlobal(pos))
