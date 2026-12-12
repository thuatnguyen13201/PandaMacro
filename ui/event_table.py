"""Bảng bên phải: chi tiết thao tác, sao chép/dán và kéo thả sắp xếp."""
from __future__ import annotations

import json

from PySide6.QtCore import (QAbstractTableModel, QByteArray, QItemSelection, QItemSelectionModel, QMimeData,
                            QModelIndex, QPoint, QRectF, QSortFilterProxyModel, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMenu, QStackedWidget, QTableView, QVBoxLayout, QWidget)

from macro.model import Annotator, MacroFormatError, format_duration, validate_event
from ui import theme
from ui.icons import make_icon
from ui.widgets import IconButton, TextIconButton

COLUMNS = ["STT", "Thời gian", "Chờ (ms)", "Loại thao tác", "Chi tiết", "Tọa độ X", "Tọa độ Y"]
COL_DELAY, COL_TYPE, COL_X, COL_Y = 2, 3, 5, 6
MIME_ROWS = "application/x-vietmacro-rows"
CLIPBOARD_TAG = "vietmacro_events"
_TYPE_ICON = {"move": "mouse", "md": "mouse", "mu": "mouse", "wheel": "wheel", "kd": "keyboard",
              "ku": "keyboard", "wait": "clock", "img": "image", "app": "window", "text": "text", "goto": "branch"}


class EventModel(QAbstractTableModel):
    """Mô hình bảng thao tác. Giữ tham chiếu trực tiếp tới list sự kiện của macro."""

    edited = Signal()
    history_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.events: list[dict] = []
        self._undo_stack: list[list[dict]] = []
        self._redo_stack: list[list[dict]] = []
        self._max_history = 30
        # Pre-format chuỗi hiển thị để data() chạy O(1) khi cuộn bảng hàng chục nghìn dòng.
        self._rows: list[tuple[str, str, str, str, str, str, str]] = []
        self._annotator = Annotator()
        self.playing_row = -1
        self.editable = True
        self._icon_cache: dict[str, object] = {}
        self._muted_color = theme.color("muted")
        self._playing_color = theme.color("playing")
        self._refresh_theme_cache()
        theme.bus.changed.connect(self._on_theme)

    def _refresh_theme_cache(self) -> None:
        self._muted_color = theme.color("muted")
        self._playing_color = theme.color("playing")
        self._icon_cache.clear()
        for t_key, icon_name in _TYPE_ICON.items():
            ckey = "rec" if t_key in ("md", "kd") else "primary" if t_key in ("wait", "img", "app", "text", "goto") else "faint"
            self._icon_cache[t_key] = make_icon(icon_name, theme.color(ckey), 16)
        self._icon_cache["end_loop"] = make_icon("end", theme.color("warn"), 16)
        self._icon_cache["stop_goto"] = make_icon("stop", theme.color("rec"), 16)
        self._warn_color = theme.color("warn")

    def _format_row(self, idx: int, ev: dict, ann: tuple[float, str, str]) -> tuple[str, str, str, str, str, str, str]:
        d = float(ev.get("d", 0.0))
        d_str = f"{d:.0f}" if d >= 10 or d == int(d) else f"{d:.1f}"
        has_xy = "x" in ev
        return (
            str(idx + 1),
            format_duration(ann[0]),
            d_str,
            ann[1],
            ann[2],
            str(ev["x"]) if has_xy else "",
            str(ev["y"]) if has_xy else "",
        )

    def _on_theme(self):
        self._refresh_theme_cache()
        if self.events:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.events) - 1, len(COLUMNS) - 1))

    # -- nạp dữ liệu & lịch sử hoàn tác ---------------------------------------------
    def set_events(self, events: list[dict]) -> None:
        self.beginResetModel()
        self.events = events
        self.playing_row = -1
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._recompute()
        self.endResetModel()
        self.history_changed.emit()

    def _push_undo(self) -> None:
        self._undo_stack.append([dict(e) for e in self.events])
        if len(self._undo_stack) > self._max_history:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self.history_changed.emit()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append([dict(e) for e in self.events])
        prev = self._undo_stack.pop()
        self.beginResetModel()
        self.events[:] = prev
        self._recompute()
        self.endResetModel()
        self.history_changed.emit()
        self.edited.emit()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append([dict(e) for e in self.events])
        nxt = self._redo_stack.pop()
        self.beginResetModel()
        self.events[:] = nxt
        self._recompute()
        self.endResetModel()
        self.history_changed.emit()
        self.edited.emit()
        return True

    def append_live(self, new_events: list[dict]) -> None:
        """Thêm sự kiện mới khi đang ghi (tính nhãn tăng dần, không dựng lại cả bảng)."""
        if not new_events:
            return
        start = len(self.events)
        self.beginInsertRows(QModelIndex(), start, start + len(new_events) - 1)
        for i, ev in enumerate(new_events):
            self.events.append(ev)
            ann = self._annotator.annotate(ev)
            self._rows.append(self._format_row(start + i, ev, ann))
        self.endInsertRows()

    def _recompute(self) -> None:
        self._annotator.reset()
        fmt = self._format_row
        ann = self._annotator.annotate
        self._rows = [fmt(i, e, ann(e)) for i, e in enumerate(self.events)]

    def refresh(self) -> None:
        self.beginResetModel()
        self._recompute()
        self.endResetModel()

    def set_playing_row(self, row: int) -> None:
        old = self.playing_row
        self.playing_row = row
        for r in (old, row):
            if 0 <= r < len(self.events):
                self.dataChanged.emit(self.index(r, 0), self.index(r, len(COLUMNS) - 1), [Qt.BackgroundRole])

    # -- Qt model API ----------------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.events)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            if section in (0, COL_DELAY, COL_X, COL_Y):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if role == Qt.DisplayRole:
            return self._rows[row][col]
        if role == Qt.EditRole:
            ev = self.events[row]
            if col == COL_DELAY:
                return float(ev.get("d", 0.0))
            return self._rows[row][col]
        if role == Qt.DecorationRole and col == COL_TYPE:
            ev = self.events[row]
            if ev["t"] == "goto" and ev.get("mode") == "end_loop":
                return self._icon_cache.get("end_loop")
            if ev["t"] == "goto" and ev.get("mode") == "stop":
                return self._icon_cache.get("stop_goto")
            return self._icon_cache.get(ev["t"])
        if role == Qt.ForegroundRole:
            if col in (0, 1, COL_X, COL_Y):
                return self._muted_color
            ev = self.events[row]
            if col == COL_TYPE and ev["t"] == "move":
                return self._muted_color
            if col == COL_TYPE and ev["t"] == "goto" and ev.get("mode") == "end_loop":
                return self._warn_color
        if role == Qt.BackgroundRole and row == self.playing_row:
            return self._playing_color
        if role == Qt.TextAlignmentRole and col in (0, 1, COL_DELAY, COL_X, COL_Y):
            return int(Qt.AlignRight | Qt.AlignVCenter) if col in (0, COL_DELAY, COL_X, COL_Y) else int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ToolTipRole:
            if col == COL_DELAY:
                return "Thời gian chờ trước thao tác này (mili giây). Nhấp đúp để sửa."
            if col in (COL_X, COL_Y) and "x" in self.events[row]:
                return "Nhấp vào tọa độ để tìm và chọn vị trí mới trên màn hình (hoặc nhập số)."
        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemIsDropEnabled if self.editable else Qt.NoItemFlags
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if not self.editable:
            return base
        base |= Qt.ItemIsDragEnabled
        if index.column() == COL_DELAY:
            return base | Qt.ItemIsEditable
        return base

    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self) -> list[str]:
        return [MIME_ROWS]

    def mimeData(self, indexes) -> QMimeData:
        rows = sorted({idx.row() for idx in indexes if idx.isValid()})
        mime = QMimeData()
        mime.setData(MIME_ROWS, QByteArray(json.dumps(rows).encode("utf-8")))
        return mime

    def setData(self, index: QModelIndex, value, role=Qt.EditRole) -> bool:
        if role != Qt.EditRole or not index.isValid():
            return False
        ev = self.events[index.row()]
        try:
            if index.column() == COL_DELAY:
                new_d = round(min(max(0.0, float(str(value).replace(",", "."))), 86_400_000.0), 1)
                if new_d == ev.get("d"):
                    return False
                self._push_undo()
                ev["d"] = new_d
            elif index.column() in (COL_X, COL_Y) and "x" in ev:
                key = "x" if index.column() == COL_X else "y"
                new_v = int(float(str(value)))
                if new_v == ev.get(key):
                    return False
                self._push_undo()
                ev[key] = new_v
            else:
                return False
        except ValueError:
            return False
        self.refresh_from(index.row())
        self.edited.emit()
        return True

    def refresh_from(self, row: int) -> None:
        self._recompute()
        if self.events:
            self.dataChanged.emit(self.index(max(0, row), 0), self.index(len(self.events) - 1, len(COLUMNS) - 1))

    # -- chỉnh sửa ------------------------------------------------------------------
    def delete_rows(self, rows: list[int]) -> None:
        if not rows:
            return
        self._push_undo()
        self.beginResetModel()
        for r in sorted(set(rows), reverse=True):
            if 0 <= r < len(self.events):
                del self.events[r]
        self._recompute()
        self.endResetModel()
        self.edited.emit()

    def set_delay_rows(self, rows: list[int], ms: float) -> None:
        if not rows:
            return
        self._push_undo()
        for r in rows:
            self.events[r]["d"] = round(max(0.0, ms), 1)
        self.refresh_from(min(rows))
        self.edited.emit()

    def insert_wait(self, row: int, ms: float) -> int:
        return self.insert_event(row, {"t": "wait", "d": round(ms, 1)})

    def insert_end_loop(self, row: int) -> int:
        return self.insert_event(row, {"t": "goto", "d": 0.0, "mode": "end_loop"})

    def insert_event(self, row: int, ev: dict) -> int:
        return self.insert_events(row, [ev])[0]

    def insert_events(self, row: int, items: list[dict]) -> list[int]:
        if not items:
            return []
        self._push_undo()
        pos = max(0, min(row, len(self.events)))
        clones = [dict(e) for e in items]
        self.beginResetModel()
        self.events[pos:pos] = clones
        self._recompute()
        self.endResetModel()
        self.edited.emit()
        return list(range(pos, pos + len(clones)))

    def update_event(self, row: int, ev: dict) -> None:
        if 0 <= row < len(self.events):
            self._push_undo()
            self.events[row] = dict(ev)
            self.refresh_from(row)
            self.edited.emit()

    def move_row(self, src: int, dst: int) -> bool:
        if not (0 <= src < len(self.events)) or not (0 <= dst < len(self.events)) or src == dst:
            return False
        self._push_undo()
        self.beginResetModel()
        ev = self.events.pop(src)
        self.events.insert(dst, ev)
        self._recompute()
        self.endResetModel()
        self.edited.emit()
        return True

    def move_rows(self, src_rows: list[int], target: int) -> list[int]:
        """Di chuyển một hoặc nhiều dòng đang chọn tới vị trí chèn `target` (0..len).

        Trả về danh sách chỉ số dòng mới sau khi di chuyển.
        """
        n = len(self.events)
        valid = sorted({r for r in src_rows if 0 <= r < n})
        if not valid:
            return []
        target = max(0, min(target, n))
        before = sum(1 for r in valid if r < target)
        insert_at = target - before
        moving = [self.events[r] for r in valid]
        valid_set = set(valid)
        remaining = [ev for i, ev in enumerate(self.events) if i not in valid_set]
        new_events = remaining[:insert_at] + moving + remaining[insert_at:]
        new_indices = list(range(insert_at, insert_at + len(moving)))
        if new_events == self.events:
            return valid
        self._push_undo()
        self.beginResetModel()
        self.events[:] = new_events
        self._recompute()
        self.endResetModel()
        self.edited.emit()
        return new_indices

    def set_coords(self, rows: list[int], x: int, y: int) -> None:
        valid = [r for r in rows if 0 <= r < len(self.events) and "x" in self.events[r]]
        if not valid:
            return
        self._push_undo()
        for r in valid:
            ev = self.events[r]
            ev["x"], ev["y"] = int(x), int(y)
            ev.pop("rx", None)
            ev.pop("ry", None)
        self.refresh_from(min(valid))
        self.edited.emit()

    def clean_mouse_moves(self) -> int:
        """Xóa toàn bộ thao tác 'Di chuyển chuột' thừa, cộng dồn độ trễ vào thao tác tiếp theo."""
        if not self.events:
            return 0
        kept: list[dict] = []
        carry = 0.0
        removed = 0
        for ev in self.events:
            if ev.get("t") == "move":
                carry += float(ev.get("d", 0.0))
                removed += 1
            else:
                item = dict(ev)
                if carry > 0.0:
                    item["d"] = round(float(item.get("d", 0.0)) + carry, 1)
                    carry = 0.0
                kept.append(item)
        if removed == 0:
            return 0
        self._push_undo()
        self.beginResetModel()
        self.events[:] = kept
        self._recompute()
        self.endResetModel()
        self.edited.emit()
        return removed

    def clear_all(self) -> None:
        if not self.events:
            return
        self._push_undo()
        self.beginResetModel()
        self.events.clear()
        self._recompute()
        self.endResetModel()
        self.edited.emit()


class MoveFilter(QSortFilterProxyModel):
    """Ẩn/hiện các dòng 'Di chuyển chuột' và xử lý kéo thả sắp xếp trực tiếp."""

    rows_reordered = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hide_moves = False

    def set_hide_moves(self, hide: bool) -> None:
        self.hide_moves = hide
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent) -> bool:
        if not self.hide_moves:
            return True
        model = self.sourceModel()
        return model.events[row]["t"] != "move"

    def flags(self, index: QModelIndex):
        if not index.isValid():
            model = self.sourceModel()
            return Qt.ItemIsDropEnabled if (model and model.editable) else Qt.NoItemFlags
        return super().flags(index)

    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self) -> list[str]:
        return [MIME_ROWS]

    def mimeData(self, indexes) -> QMimeData:
        src_rows = sorted({self.mapToSource(idx).row() for idx in indexes if idx.isValid()})
        mime = QMimeData()
        mime.setData(MIME_ROWS, QByteArray(json.dumps(src_rows).encode("utf-8")))
        return mime

    def canDropMimeData(self, data, action, row, column, parent) -> bool:
        model = self.sourceModel()
        if not model or not model.editable or action != Qt.MoveAction:
            return False
        if parent.isValid():
            return False
        return data.hasFormat(MIME_ROWS)

    def dropMimeData(self, data, action, row, column, parent) -> bool:
        if not self.canDropMimeData(data, action, row, column, parent):
            return False
        model: EventModel = self.sourceModel()
        try:
            src_rows = json.loads(bytes(data.data(MIME_ROWS)).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        if not isinstance(src_rows, list) or not src_rows:
            return False
        if row < 0 or row >= self.rowCount():
            dst_src = len(model.events)
        else:
            dst_src = self.mapToSource(self.index(row, 0)).row()
        new_rows = model.move_rows([int(r) for r in src_rows], dst_src)
        if new_rows:
            QTimer.singleShot(0, lambda r=new_rows: self.rows_reordered.emit(r))
        return True


class _DraggableTable(QTableView):
    """QTableView kéo thả nhiều dòng mượt mà, không gọi clearOrRemove thừa của Qt."""

    def startDrag(self, supportedActions) -> None:
        indexes = self.selectionModel().selectedRows()
        if not indexes:
            return
        mime = self.model().mimeData(indexes)
        if mime is None:
            return
        drag = QDrag(self)
        drag.setMimeData(mime)
        # Vẽ thẻ nhỏ bám theo con trỏ cho người dùng biết số thao tác đang kéo.
        count = len(indexes)
        text = f"Di chuyển {count} thao tác"
        font = theme.app_font(9.5, QFont.DemiBold)
        fm = QFontMetrics(font)
        w_px, h_px = fm.horizontalAdvance(text) + 24, 30
        pm = QPixmap(w_px, h_px)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        t = theme.tokens()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["primary"]))
        p.drawRoundedRect(QRectF(0, 0, w_px, h_px), 8, 8)
        p.setPen(QColor(t["on_primary"]))
        p.setFont(font)
        p.drawText(QRectF(0, 0, w_px, h_px), Qt.AlignCenter, text)
        p.end()
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(12, h_px // 2))
        drag.exec(Qt.MoveAction)


class EventPanel(QFrame):
    name_changed = Signal(str)
    clear_requested = Signal()
    set_delay_requested = Signal(list)
    add_image_requested = Signal()
    wait_image_requested = Signal()
    edit_image_requested = Signal(int)
    pick_coord_requested = Signal(int)   # row >= 0 để sửa tọa độ dòng đó, -1 để thêm thao tác tọa độ mới
    add_text_requested = Signal()
    edit_text_requested = Signal(int)
    add_goto_requested = Signal()
    edit_goto_requested = Signal(int)
    play_from_requested = Signal(int)
    clean_moves_requested = Signal()
    status_hint = Signal(str)

    # Bộ nhớ tạm dùng chung để sao chép / dán thao tác giữa các macro khác nhau.
    _clipboard: list[dict] = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 8)
        lay.setSpacing(6)

        head = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("MacroName")
        self.name_edit.setPlaceholderText("Tên macro")
        self.name_edit.setMaxLength(120)
        self.name_edit.setToolTip("Nhấp để đổi tên, nhấn Enter để lưu")
        self.name_edit.editingFinished.connect(lambda: self.name_changed.emit(self.name_edit.text().strip()))
        self.meta = QLabel("")
        self.meta.setObjectName("Muted")
        head.addWidget(self.name_edit, 1)
        head.addWidget(self.meta, 0, Qt.AlignRight | Qt.AlignVCenter)
        lay.addLayout(head)

        # Hàng công cụ 1: chèn bước mới & bộ lọc hiển thị
        tools_add = QHBoxLayout()
        tools_add.setSpacing(6)
        self.btn_add_image = TextIconButton("image", "Tìm hình ảnh")
        self.btn_wait_image = TextIconButton("eye", "Chờ hình ảnh")
        self.btn_pick_coord = TextIconButton("target", "Chọn tọa độ")
        self.btn_add_text = TextIconButton("text", "Gõ chữ")
        self.btn_add_goto = TextIconButton("branch", "Chuyển bước")
        self.btn_add_end = TextIconButton("end", "End")
        self.btn_add_wait = TextIconButton("clock_plus", "Thêm chờ")
        self.btn_add_image.setToolTip("Chèn bước tìm kiếm hình ảnh trên màn hình và rẽ nhánh Nếu thấy / Không thấy")
        self.btn_wait_image.setToolTip("Chờ tới khi hình ảnh xuất hiện trên màn hình mới thực hiện bước tiếp theo")
        self.btn_pick_coord.setToolTip("Tìm tọa độ trên màn hình (kính lúp) để sửa dòng đang chọn hoặc chèn bước nhấp chuột mới")
        self.btn_add_text.setToolTip("Chèn bước gõ văn bản tiếng Việt có dấu (hỗ trợ tự điền {NGAY}, {GIO})")
        self.btn_add_goto.setToolTip("Chèn bước nhảy tới dòng khác, chạy macro con hoặc kết thúc vòng lặp")
        self.btn_add_end.setToolTip("Chèn nhanh bước End: kết thúc vòng lặp hiện tại ngay tại đây (bỏ qua các bước phía dưới)")
        self.btn_add_wait.setToolTip("Chèn 1 giây chờ sau dòng đang chọn (nhấp đúp ô Chờ để chỉnh)")
        for b in (self.btn_add_image, self.btn_wait_image, self.btn_pick_coord, self.btn_add_text, self.btn_add_goto, self.btn_add_end, self.btn_add_wait):
            tools_add.addWidget(b)
        tools_add.addStretch(1)
        self.chk_hide_moves = QCheckBox("Ẩn di chuyển chuột")
        tools_add.addWidget(self.chk_hide_moves)
        lay.addLayout(tools_add)

        # Hàng công cụ 2: hoàn tác, chỉnh sửa, sao chép/dán & sắp xếp thao tác
        tools_edit = QHBoxLayout()
        tools_edit.setSpacing(6)
        self.btn_undo = IconButton("undo", "Hoàn tác (Ctrl + Z)")
        self.btn_redo = IconButton("redo", "Làm lại (Ctrl + Y)")
        self.btn_copy = TextIconButton("copy", "Sao chép")
        self.btn_paste = TextIconButton("paste", "Dán")
        self.btn_set_delay = TextIconButton("clock", "Đổi chờ")
        self.btn_up = TextIconButton("up", "Lên")
        self.btn_down = TextIconButton("down", "Xuống")
        self.btn_delete = TextIconButton("trash", "Xóa")
        self.btn_clean_moves = TextIconButton("broom", "Dọn chuột thừa")
        self.btn_clear = TextIconButton("clear", "Xóa toàn bộ", kind="danger")
        self.btn_copy.setToolTip("Sao chép các thao tác đang chọn (Ctrl + C)")
        self.btn_paste.setToolTip("Dán thao tác đã sao chép vào sau dòng đang chọn (Ctrl + V)")
        self.btn_set_delay.setToolTip("Đặt thời gian chờ cho các dòng đang chọn")
        self.btn_up.setToolTip("Đưa các thao tác đang chọn lên trên (Alt + ↑ hoặc giữ chuột kéo)")
        self.btn_down.setToolTip("Đưa các thao tác đang chọn xuống dưới (Alt + ↓ hoặc giữ chuột kéo)")
        self.btn_delete.setToolTip("Xóa các thao tác đang chọn (Delete)")
        self.btn_clean_moves.setToolTip("Xóa toàn bộ các bước Di chuyển chuột thừa để macro gọn và chạy nhanh hơn")
        for b in (self.btn_undo, self.btn_redo, self.btn_copy, self.btn_paste, self.btn_set_delay, self.btn_up, self.btn_down, self.btn_delete):
            tools_edit.addWidget(b)
        tools_edit.addStretch(1)
        tools_edit.addWidget(self.btn_clean_moves)
        tools_edit.addWidget(self.btn_clear)
        lay.addLayout(tools_edit)

        self.model = EventModel(self)
        self.proxy = MoveFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.rows_reordered.connect(self._on_rows_reordered)
        self.table = _DraggableTable()
        self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setDragEnabled(True)
        self.table.setAcceptDrops(True)
        self.table.setDropIndicatorShown(True)
        self.table.setDragDropMode(QAbstractItemView.DragDrop)
        self.table.setDefaultDropAction(Qt.MoveAction)
        self.table.setDragDropOverwriteMode(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        vh = self.table.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(30)
        vh.setSectionResizeMode(QHeaderView.Fixed)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setStretchLastSection(False)
        widths = [64, 86, 84, 170, 0, 84, 84]
        for i, wdt in enumerate(widths):
            if wdt:
                hh.setSectionResizeMode(i, QHeaderView.Interactive)
                self.table.setColumnWidth(i, wdt)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)

        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(1)
        self.empty_title = QLabel("Chưa có thao tác nào")
        self.empty_title.setObjectName("EmptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_text = QLabel("Nhấn Ghi (F6) để bắt đầu ghi thao tác chuột và bàn phím.\n"
                                 "Nhấn Dừng (F8) khi xong, các thao tác sẽ hiện ở đây.")
        self.empty_text.setObjectName("EmptyText")
        self.empty_text.setAlignment(Qt.AlignCenter)
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_text)
        el.addStretch(2)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(empty)
        lay.addWidget(self.stack, 1)

        self.chk_hide_moves.toggled.connect(self.proxy.set_hide_moves)
        self.btn_add_image.clicked.connect(self.add_image_requested)
        self.btn_wait_image.clicked.connect(self.wait_image_requested)
        self.btn_pick_coord.clicked.connect(self._on_pick_coord_btn)
        self.btn_add_text.clicked.connect(self.add_text_requested)
        self.btn_add_goto.clicked.connect(self.add_goto_requested)
        self.btn_add_end.clicked.connect(self._add_end_loop)
        self.btn_add_wait.clicked.connect(self._add_wait)
        self.btn_undo.clicked.connect(self.undo_edit)
        self.btn_redo.clicked.connect(self.redo_edit)
        self.btn_copy.clicked.connect(self.copy_selected)
        self.btn_paste.clicked.connect(self.paste_events)
        self.btn_set_delay.clicked.connect(lambda: self.set_delay_requested.emit(self.selected_rows()))
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down.clicked.connect(lambda: self._move(1))
        self.btn_delete.clicked.connect(self._delete)
        self.btn_clean_moves.clicked.connect(self.clean_moves_requested)
        self.btn_clear.clicked.connect(self.clear_requested)
        self.table.clicked.connect(self._on_cell_clicked)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_tools())
        self.model.modelReset.connect(self._update_stack)
        self.model.rowsInserted.connect(self._update_stack)
        self.model.history_changed.connect(self._update_tools)
        self._editing_enabled = True
        self._update_stack()

    # -- tiện ích chọn dòng --------------------------------------------------------------
    def selected_rows(self) -> list[int]:
        rows = {self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()}
        return sorted(rows)

    def select_source_rows(self, rows: list[int]) -> None:
        sel = QItemSelection()
        for r in rows:
            idx = self.proxy.mapFromSource(self.model.index(r, 0))
            if idx.isValid():
                sel.select(idx, self.proxy.index(idx.row(), len(COLUMNS) - 1))
        sm = self.table.selectionModel()
        sm.select(sel, QItemSelectionModel.ClearAndSelect)
        if rows:
            idx = self.proxy.mapFromSource(self.model.index(rows[0], 0))
            if idx.isValid():
                sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
                self.table.scrollTo(idx)
        self._update_tools()

    def _on_rows_reordered(self, new_rows: list[int]) -> None:
        self.select_source_rows(new_rows)

    def _update_stack(self, *_):
        self.stack.setCurrentIndex(0 if self.model.events else 1)
        self._update_tools()

    def set_editing_enabled(self, enabled: bool) -> None:
        self._editing_enabled = enabled
        self.model.editable = enabled
        self.table.setDragEnabled(enabled)
        self.table.setAcceptDrops(enabled)
        self.name_edit.setReadOnly(not enabled)
        self._update_tools()

    def _has_clipboard(self) -> bool:
        if EventPanel._clipboard:
            return True
        return bool(self._read_system_clipboard())

    def _update_tools(self) -> None:
        e = self._editing_enabled and self.name_edit.isEnabled()
        rows = self.selected_rows() if e else []
        has_events = bool(self.model.events)
        self.btn_add_image.setEnabled(e)
        self.btn_wait_image.setEnabled(e)
        self.btn_pick_coord.setEnabled(e)
        self.btn_add_text.setEnabled(e)
        self.btn_add_goto.setEnabled(e)
        self.btn_add_end.setEnabled(e)
        self.btn_add_wait.setEnabled(e)
        self.btn_undo.setEnabled(e and self.model.can_undo())
        self.btn_redo.setEnabled(e and self.model.can_redo())
        self.btn_copy.setEnabled(e and bool(rows))
        self.btn_paste.setEnabled(e and self._has_clipboard())
        self.btn_set_delay.setEnabled(e and bool(rows))
        self.btn_delete.setEnabled(e and bool(rows))
        self.btn_up.setEnabled(e and bool(rows) and rows[0] > 0)
        self.btn_down.setEnabled(e and bool(rows) and rows[-1] < len(self.model.events) - 1)
        has_moves = any(ev.get("t") == "move" for ev in self.model.events)
        self.btn_clean_moves.setEnabled(e and has_moves)
        self.btn_clear.setEnabled(e and has_events)

    # -- sao chép / dán / nhân bản -------------------------------------------------------
    @staticmethod
    def _read_system_clipboard() -> list[dict]:
        cb = QApplication.clipboard()
        if cb is None:
            return []
        text = cb.text()
        if not text or CLIPBOARD_TAG not in text:
            return []
        try:
            data = json.loads(text)
            raw = data.get(CLIPBOARD_TAG) if isinstance(data, dict) else None
            if not isinstance(raw, list) or not raw:
                return []
            return [validate_event(ev, i) for i, ev in enumerate(raw)]
        except (ValueError, MacroFormatError):
            return []

    def copy_selected(self) -> int:
        if not self._editing_enabled:
            return 0
        rows = self.selected_rows()
        if not rows:
            return 0
        copied = [dict(self.model.events[r]) for r in rows]
        EventPanel._clipboard = copied
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(json.dumps({CLIPBOARD_TAG: copied}, ensure_ascii=False, separators=(",", ":")))
        self._update_tools()
        self.status_hint.emit(f"Đã sao chép {len(copied)} thao tác.")
        return len(copied)

    def paste_events(self) -> int:
        if not self._editing_enabled or not self.name_edit.isEnabled():
            return 0
        items = self._read_system_clipboard() or EventPanel._clipboard
        if not items:
            return 0
        rows = self.selected_rows()
        pos = rows[-1] + 1 if rows else len(self.model.events)
        inserted = self.model.insert_events(pos, items)
        self.select_source_rows(inserted)
        self.status_hint.emit(f"Đã dán {len(inserted)} thao tác.")
        return len(inserted)

    def duplicate_selected(self) -> int:
        if not self._editing_enabled:
            return 0
        rows = self.selected_rows()
        if not rows:
            return 0
        items = [dict(self.model.events[r]) for r in rows]
        inserted = self.model.insert_events(rows[-1] + 1, items)
        self.select_source_rows(inserted)
        self.status_hint.emit(f"Đã nhân bản {len(inserted)} thao tác.")
        return len(inserted)

    # -- thao tác chỉnh sửa ---------------------------------------------------------------
    def _on_pick_coord_btn(self) -> None:
        rows = self.selected_rows()
        if len(rows) == 1 and "x" in self.model.events[rows[0]]:
            self.pick_coord_requested.emit(rows[0])
        else:
            self.pick_coord_requested.emit(-1)

    def _on_cell_clicked(self, proxy_index: QModelIndex) -> None:
        """Click trực tiếp vào cột Tọa độ X hoặc Y trên dòng chuột -> mở công cụ tìm tọa độ."""
        if not self._editing_enabled or not proxy_index.isValid():
            return
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        src = self.proxy.mapToSource(proxy_index)
        if src.column() in (COL_X, COL_Y) and "x" in self.model.events[src.row()]:
            self.pick_coord_requested.emit(src.row())

    def _on_double_click(self, proxy_index: QModelIndex) -> None:
        if not self._editing_enabled or not proxy_index.isValid():
            return
        src = self.proxy.mapToSource(proxy_index)
        if src.column() == COL_DELAY:
            return
        t = self.model.events[src.row()]["t"]
        if t == "img":
            self.edit_image_requested.emit(src.row())
        elif t == "text":
            self.edit_text_requested.emit(src.row())
        elif t == "goto":
            self.edit_goto_requested.emit(src.row())
        elif src.column() in (COL_X, COL_Y) and "x" in self.model.events[src.row()]:
            self.pick_coord_requested.emit(src.row())

    def _add_wait(self) -> None:
        rows = self.selected_rows()
        pos = rows[-1] + 1 if rows else len(self.model.events)
        row = self.model.insert_wait(pos, 1000.0)
        self.select_source_rows([row])
        idx = self.proxy.mapFromSource(self.model.index(row, COL_DELAY))
        self.table.setFocus()
        self.table.edit(idx)

    def _add_end_loop(self) -> None:
        rows = self.selected_rows()
        pos = rows[-1] + 1 if rows else len(self.model.events)
        row = self.model.insert_end_loop(pos)
        self.select_source_rows([row])
        self.status_hint.emit(f"Đã chèn bước End (kết thúc vòng lặp) tại bước {row + 1}.")

    def _delete(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        nxt = rows[0]
        self.model.delete_rows(rows)
        if self.model.events:
            self.select_source_rows([min(nxt, len(self.model.events) - 1)])

    def _move(self, direction: int) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        if direction < 0:
            first_proxy = self.proxy.mapFromSource(self.model.index(rows[0], 0)).row()
            if first_proxy <= 0:
                return
            dst_src = self.proxy.mapToSource(self.proxy.index(first_proxy - 1, 0)).row()
        else:
            last_proxy = self.proxy.mapFromSource(self.model.index(rows[-1], 0)).row()
            if last_proxy >= self.proxy.rowCount() - 1:
                return
            next_src = self.proxy.mapToSource(self.proxy.index(last_proxy + 1, 0)).row()
            dst_src = next_src + 1
        new_rows = self.model.move_rows(rows, dst_src)
        if new_rows:
            self.select_source_rows(new_rows)

    def _context_menu(self, pos) -> None:
        if not self._editing_enabled:
            return
        idx = self.table.indexAt(pos)
        if idx.isValid() and not self.table.selectionModel().isRowSelected(idx.row(), QModelIndex()):
            self.table.selectRow(idx.row())
        rows = self.selected_rows()
        menu = QMenu(self)
        c = theme.color("muted")
        if rows:
            act_play_from = menu.addAction(make_icon("play", theme.color("primary"), 16),
                                           f"Phát thử từ bước {rows[0] + 1}",
                                           lambda r=rows[0]: self.play_from_requested.emit(r))
            if len(rows) == 1:
                ev0 = self.model.events[rows[0]]
                if "x" in ev0:
                    menu.addAction(make_icon("target", theme.color("primary"), 16),
                                   "Tìm & chọn tọa độ trên màn hình…",
                                   lambda r=rows[0]: self.pick_coord_requested.emit(r))
                elif ev0["t"] == "img":
                    menu.addAction(make_icon("image", theme.color("primary"), 16),
                                   "Sửa thao tác hình ảnh…",
                                   lambda r=rows[0]: self.edit_image_requested.emit(r))
                elif ev0["t"] == "text":
                    menu.addAction(make_icon("text", theme.color("primary"), 16),
                                   "Sửa nội dung văn bản…",
                                   lambda r=rows[0]: self.edit_text_requested.emit(r))
                elif ev0["t"] == "goto":
                    menu.addAction(make_icon("branch", theme.color("primary"), 16),
                                   "Sửa bước chuyển / rẽ nhánh…",
                                   lambda r=rows[0]: self.edit_goto_requested.emit(r))
            menu.addSeparator()
        act_copy = menu.addAction(make_icon("copy", c, 16), "Sao chép\tCtrl+C", self.copy_selected)
        act_paste = menu.addAction(make_icon("paste", c, 16), "Dán\tCtrl+V", self.paste_events)
        act_dup = menu.addAction(make_icon("copy", c, 16), "Nhân bản\tCtrl+D", self.duplicate_selected)
        act_copy.setEnabled(bool(rows))
        act_paste.setEnabled(self._has_clipboard())
        act_dup.setEnabled(bool(rows))
        menu.addSeparator()
        act_delay = menu.addAction(make_icon("clock", c, 16), "Đổi thời gian chờ…",
                                   lambda: self.set_delay_requested.emit(rows))
        act_up = menu.addAction(make_icon("up", c, 16), "Đưa lên\tAlt+↑", lambda: self._move(-1))
        act_down = menu.addAction(make_icon("down", c, 16), "Đưa xuống\tAlt+↓", lambda: self._move(1))
        act_delay.setEnabled(bool(rows))
        act_up.setEnabled(bool(rows) and rows[0] > 0)
        act_down.setEnabled(bool(rows) and rows[-1] < len(self.model.events) - 1)
        menu.addAction(make_icon("end", theme.color("warn"), 16),
                       "Chèn bước End (kết thúc vòng lặp)", self._add_end_loop)
        menu.addSeparator()
        act_del = menu.addAction(make_icon("trash", theme.color("rec"), 16), "Xóa thao tác\tDelete", self._delete)
        act_del.setEnabled(bool(rows))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def undo_edit(self) -> bool:
        if self._editing_enabled and self.model.undo():
            self.status_hint.emit("Đã hoàn tác thao tác vừa rồi.")
            return True
        return False

    def redo_edit(self) -> bool:
        if self._editing_enabled and self.model.redo():
            self.status_hint.emit("Đã làm lại thao tác.")
            return True
        return False

    def keyPressEvent(self, e):
        if not self._editing_enabled:
            return super().keyPressEvent(e)
        if e.matches(QKeySequence.Undo):
            self.undo_edit()
        elif e.matches(QKeySequence.Redo) or ((e.modifiers() & Qt.ControlModifier) and e.key() == Qt.Key_Y):
            self.redo_edit()
        elif e.matches(QKeySequence.Copy):
            self.copy_selected()
        elif e.matches(QKeySequence.Paste):
            self.paste_events()
        elif (e.modifiers() & Qt.ControlModifier) and e.key() == Qt.Key_D:
            self.duplicate_selected()
        elif e.key() == Qt.Key_Delete:
            self._delete()
        elif (e.modifiers() & Qt.AltModifier) and e.key() == Qt.Key_Up:
            self._move(-1)
        elif (e.modifiers() & Qt.AltModifier) and e.key() == Qt.Key_Down:
            self._move(1)
        else:
            super().keyPressEvent(e)
