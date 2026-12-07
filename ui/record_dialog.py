"""Hộp thoại hiện lên khi bấm Ghi: tạo macro mới hoặc chọn macro có sẵn để quay tiếp."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QVBoxLayout)

from macro.model import Macro, default_macro_name


class RecordTargetDialog(QDialog):
    """Cho phép chọn quay thành macro mới hoặc quay tiếp vào một macro đã lưu."""

    def __init__(self, macros: list[Macro], current: Macro | None = None,
                 selected_row: int | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bắt đầu ghi thao tác")
        self.setMinimumWidth(480)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self._macros = macros
        self._current = current
        self._selected_row = selected_row

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        intro = QLabel("Chọn nơi lưu các thao tác sắp ghi:")
        intro.setObjectName("PanelTitle")
        root.addWidget(intro)

        # --- Tùy chọn 1: Tạo macro mới ---
        box_new = QFrame()
        box_new.setObjectName("Panel")
        nl = QVBoxLayout(box_new)
        nl.setContentsMargins(14, 12, 14, 12)
        nl.setSpacing(8)
        self.rb_new = QRadioButton("Tạo macro mới")
        self.edit_name = QLineEdit(default_macro_name())
        self.edit_name.setMaxLength(120)
        self.edit_name.setPlaceholderText("Nhập tên macro mới…")
        nl.addWidget(self.rb_new)
        nl.addWidget(self.edit_name)
        root.addWidget(box_new)

        # --- Tùy chọn 2: Quay tiếp vào macro có sẵn ---
        box_append = QFrame()
        box_append.setObjectName("Panel")
        al = QVBoxLayout(box_append)
        al.setContentsMargins(14, 12, 14, 12)
        al.setSpacing(8)
        self.rb_append = QRadioButton("Quay tiếp vào macro đã có")
        self.combo_macro = QComboBox()
        for m in macros:
            self.combo_macro.addItem(f"{m.name}  ({m.count} thao tác)", m.id)
        self.combo_pos = QComboBox()
        self.combo_pos.addItem("Nối tiếp vào cuối macro", "end")
        if current is not None and selected_row is not None and 0 <= selected_row < current.count:
            self.combo_pos.addItem(f"Chèn ngay sau thao tác số {selected_row + 1}", "after")

        al.addWidget(self.rb_append)
        al.addWidget(self.combo_macro)
        al.addWidget(self.combo_pos)
        root.addWidget(box_append)

        self._group = QButtonGroup(self)
        self._group.addButton(self.rb_new)
        self._group.addButton(self.rb_append)

        has_macros = bool(macros)
        self.rb_append.setEnabled(has_macros)
        if has_macros and current is not None:
            idx = self.combo_macro.findData(current.id)
            if idx >= 0:
                self.combo_macro.setCurrentIndex(idx)
            # Nếu macro đang chọn chưa có thao tác nào (vừa tạo mới) -> chọn sẵn quay tiếp vào nó.
            if current.count == 0:
                self.rb_append.setChecked(True)
            else:
                self.rb_new.setChecked(True)
        else:
            self.rb_new.setChecked(True)

        self.rb_new.toggled.connect(self._sync)
        self.rb_append.toggled.connect(self._sync)
        self.combo_macro.currentIndexChanged.connect(self._sync)
        self._sync()

        note = QLabel("Nhấn F7 để tạm dừng/tiếp tục, F8 để dừng ghi.")
        note.setObjectName("Faint")
        root.addWidget(note)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy")
        self.btn_start = QPushButton("Bắt đầu ghi")
        self.btn_start.setProperty("kind", "primary")
        self.btn_start.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        self.btn_start.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_start)
        root.addLayout(btns)

    def _sync(self) -> None:
        is_new = self.rb_new.isChecked()
        self.edit_name.setEnabled(is_new)
        self.combo_macro.setEnabled(not is_new and bool(self._macros))
        # Chỉ cho phép "Chèn sau dòng đang chọn" khi đang chọn đúng macro hiện hành
        same_as_current = (
            not is_new
            and self._current is not None
            and self.combo_macro.currentData() == self._current.id
        )
        if not same_as_current and self.combo_pos.currentData() == "after":
            self.combo_pos.setCurrentIndex(0)
        self.combo_pos.setEnabled(not is_new and bool(self._macros))
        if self.combo_pos.count() > 1:
            model = self.combo_pos.model()
            item = model.item(1) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(same_as_current)

    def selection(self) -> tuple[str, str | None, int | None]:
        """Trả về (mode, value, insert_at):
        - ("new", ten_macro, None)
        - ("append", macro_id, None hoặc chỉ số chèn)
        """
        if self.rb_new.isChecked() or not self._macros:
            name = self.edit_name.text().strip() or default_macro_name()
            return "new", name, None
        macro_id = self.combo_macro.currentData()
        insert_at = None
        if (
            self.combo_pos.currentData() == "after"
            and self._current is not None
            and macro_id == self._current.id
            and self._selected_row is not None
        ):
            insert_at = self._selected_row + 1
        return "append", macro_id, insert_at
