"""Reusable Windows 11 Fluent Dark card, toggle switch, segmented group, and status pill."""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class FluentCard(QFrame):
    """Elevated rounded card container with optional header title/subtitle."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("FluentCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(18, 16, 18, 16)
        self.root_layout.setSpacing(12)

        self.header_widget: QWidget | None = None
        self.header_right_layout: QHBoxLayout | None = None
        if title or subtitle:
            self.header_widget = QWidget(self)
            h = QHBoxLayout(self.header_widget)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)

            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            self.title_label = QLabel(title)
            self.title_label.setObjectName("CardTitle")
            text_col.addWidget(self.title_label)
            self.subtitle_label: QLabel | None = None
            if subtitle:
                self.subtitle_label = QLabel(subtitle)
                self.subtitle_label.setObjectName("CardSubtitle")
                self.subtitle_label.setWordWrap(True)
                text_col.addWidget(self.subtitle_label)
            h.addLayout(text_col, 1)

            self.header_right_layout = QHBoxLayout()
            self.header_right_layout.setSpacing(8)
            h.addLayout(self.header_right_layout)
            self.root_layout.addWidget(self.header_widget)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(10)
        self.root_layout.addLayout(self.body)

    def add_header_widget(self, widget: QWidget) -> None:
        if self.header_right_layout is not None:
            self.header_right_layout.addWidget(widget)


class ToggleSwitch(QWidget):
    """Smooth Windows 11 pill toggle switch."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._thumb_pos = 1.0 if checked else 0.0
        self.setFixedSize(44, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_thumb_pos(self) -> float:
        return self._thumb_pos

    def _set_thumb_pos(self, val: float) -> None:
        self._thumb_pos = val
        self.update()

    thumbPos = Property(float, _get_thumb_pos, _set_thumb_pos)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = True) -> None:
        if self._checked == checked:
            return
        self._checked = checked
        target = 1.0 if checked else 0.0
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._thumb_pos)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._thumb_pos = target
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, animate=True)
            self.toggled.emit(self._checked)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        r = h / 2.0

        enabled = self.isEnabled()
        if self._checked:
            bg = QColor("#3B82F6") if enabled else QColor("#253652")
            border = QColor("#60A5FA") if enabled else QColor("#33486B")
        else:
            bg = QColor("#1F2430") if enabled else QColor("#171A21")
            border = QColor("#4B5563") if enabled else QColor("#2B303A")

        p.setBrush(bg)
        p.setPen(border)
        p.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), r - 1.0, r - 1.0)

        knob_d = h - 8.0
        x = 4.0 + self._thumb_pos * (w - knob_d - 8.0)
        knob_color = QColor("#FFFFFF") if enabled else QColor("#6B7280")
        p.setBrush(knob_color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(x, 4.0, knob_d, knob_d))
        p.end()


class SegmentedButtonGroup(QWidget):
    """Row of mutually exclusive pill buttons mapped to arbitrary values."""

    selection_changed = Signal(object)

    def __init__(self, options: Sequence[tuple[str, Any]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._buttons: list[tuple[QPushButton, Any]] = []
        self._current_value: Any = None

        for label, value in options:
            btn = QPushButton(label)
            btn.setObjectName("SegButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked, v=value: self._on_clicked(v))
            self._layout.addWidget(btn)
            self._buttons.append((btn, value))

    def _on_clicked(self, value: Any) -> None:
        self.set_value(value)
        self.selection_changed.emit(value)

    def set_value(self, value: Any) -> None:
        self._current_value = value
        for btn, val in self._buttons:
            btn.blockSignals(True)
            btn.setChecked(val == value)
            btn.blockSignals(False)

    def value(self) -> Any:
        return self._current_value

    def setEnabled(self, enabled: bool) -> None:  # type: ignore[override]
        super().setEnabled(enabled)
        for btn, _ in self._buttons:
            btn.setEnabled(enabled)


class StatusPill(QFrame):
    """Compact colored indicator dot + text pill for the header bar."""

    def __init__(self, text: str, color: str = "#6B7280", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = color
        self.setStyleSheet(
            "QFrame { background-color: #1B1F28; border: 1px solid #2C3240; border-radius: 12px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 11, 4)
        layout.setSpacing(6)

        self._dot = QLabel()
        self._dot.setFixedSize(8, 8)
        layout.addWidget(self._dot)

        self._label = QLabel(text)
        self._label.setStyleSheet(
            "border: none; background: transparent; font-size: 11px; font-weight: 600; color: #E5E7EB;"
        )
        layout.addWidget(self._label)
        self.set_status(text, color)

    def set_status(self, text: str, color: str) -> None:
        self._color = color
        self._label.setText(text)
        self._dot.setStyleSheet(f"border: none; background-color: {color}; border-radius: 4px;")
