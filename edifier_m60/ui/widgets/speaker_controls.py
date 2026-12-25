"""Tactile studio-monitor audio instruments: RotaryKnob and AnalogVuGauge."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget


class RotaryKnob(QWidget):
    """Brushed dark-anodized rotary knob with 270° arc, drag, wheel, and double-click mute."""

    value_changed = Signal(int)
    value_committed = Signal(int)
    double_clicked = Signal()

    _START_DEG = 225.0   # bottom-left (standard Qt 0° = 3 o'clock, CCW positive)
    _SPAN_DEG = -270.0   # sweeps clockwise through top to bottom-right (-45°)

    def __init__(
        self,
        title: str,
        minimum: int = 0,
        maximum: int = 100,
        step: int = 1,
        accent_color: str = "#3B82F6",
        suffix: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._min = int(minimum)
        self._max = max(self._min + 1, int(maximum))
        self._step = max(1, int(step))
        self._value = self._min
        self._accent = QColor(accent_color)
        self._suffix = suffix
        self._override_text: str | None = None

        self._dragging = False
        self._drag_start_y = 0.0
        self._drag_start_value = self._value
        self._hovered = False

        self.setFixedSize(118, 126)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(f"{title}: drag vertically or scroll to adjust, double-click to mute/unmute.")

    def value(self) -> int:
        return self._value

    def set_range(self, minimum: int, maximum: int) -> None:
        self._min = int(minimum)
        self._max = max(self._min + 1, int(maximum))
        self._value = max(self._min, min(self._max, self._value))
        self.update()

    def set_value(self, val: int) -> None:
        clamped = max(self._min, min(self._max, int(val)))
        if clamped != self._value:
            self._value = clamped
            self.update()

    def set_override_text(self, text: str | None) -> None:
        if text != self._override_text:
            self._override_text = text
            self.update()

    def set_accent_color(self, color: str) -> None:
        self._accent = QColor(color)
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start_y = event.position().y()
            self._drag_start_value = self._value
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._dragging and self.isEnabled():
            dy = self._drag_start_y - event.position().y()
            span = self._max - self._min
            new_val = int(round(self._drag_start_value + (dy / 120.0) * span))
            clamped = max(self._min, min(self._max, new_val))
            if clamped != self._value:
                self._value = clamped
                self.value_changed.emit(self._value)
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.value_committed.emit(self._value)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        if not self.isEnabled():
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        direction = 1 if delta > 0 else -1
        new_val = max(self._min, min(self._max, self._value + direction * self._step))
        if new_val != self._value:
            self._value = new_val
            self.value_changed.emit(self._value)
            self.value_committed.emit(self._value)
            self.update()
        event.accept()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        enabled = self.isEnabled()
        cx = self.width() / 2.0
        cy = 51.0
        arc_r = 42.0
        knob_r = 32.0

        frac = (self._value - self._min) / max(1.0, float(self._max - self._min))
        frac = max(0.0, min(1.0, frac))

        arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2)

        # Background track arc
        track_pen = QPen(QColor("#262C38"), 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(track_pen)
        p.drawArc(arc_rect, int(self._START_DEG * 16), int(self._SPAN_DEG * 16))

        # Active accent arc + soft outer glow
        if enabled and frac > 0.005:
            glow_color = QColor(self._accent)
            glow_color.setAlpha(65)
            p.setPen(QPen(glow_color, 9.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(arc_rect, int(self._START_DEG * 16), int(self._SPAN_DEG * frac * 16))

            active_pen = QPen(self._accent, 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(active_pen)
            p.drawArc(arc_rect, int(self._START_DEG * 16), int(self._SPAN_DEG * frac * 16))

        # Subtle tick marks around outer perimeter
        p.setPen(QPen(QColor("#394152"), 1.2))
        for i in range(11):
            t = i / 10.0
            deg = 225.0 - t * 270.0
            rad = math.radians(deg)
            r1 = arc_r + 6.5
            r2 = arc_r + (9.5 if i in (0, 5, 10) else 8.0)
            p.drawLine(
                QPointF(cx + math.cos(rad) * r1, cy - math.sin(rad) * r1),
                QPointF(cx + math.cos(rad) * r2, cy - math.sin(rad) * r2),
            )

        # Brushed metal dial body
        outer_grad = QRadialGradient(QPointF(cx - 8, cy - 10), knob_r * 1.4)
        outer_grad.setColorAt(0.0, QColor("#353C4B" if enabled else "#232731"))
        outer_grad.setColorAt(0.65, QColor("#1A1E27" if enabled else "#151820"))
        outer_grad.setColorAt(1.0, QColor("#0F1218"))
        p.setBrush(outer_grad)
        rim_color = self._accent if (enabled and (self._hovered or self._dragging)) else QColor("#3A4254")
        p.setPen(QPen(rim_color, 1.5))
        p.drawEllipse(QPointF(cx, cy), knob_r, knob_r)

        # Conical brushed highlight sheen
        sheen = QConicalGradient(QPointF(cx, cy), 45)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 18 if enabled else 6))
        sheen.setColorAt(0.25, QColor(0, 0, 0, 0))
        sheen.setColorAt(0.5, QColor(255, 255, 255, 14 if enabled else 5))
        sheen.setColorAt(0.75, QColor(0, 0, 0, 0))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 18 if enabled else 6))
        p.setBrush(sheen)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), knob_r - 2.0, knob_r - 2.0)

        # Indicator notch on dial perimeter
        if enabled:
            angle_deg = 225.0 - frac * 270.0
            rad = math.radians(angle_deg)
            p.setPen(QPen(self._accent.lighter(135), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(
                QPointF(cx + math.cos(rad) * (knob_r - 10.5), cy - math.sin(rad) * (knob_r - 10.5)),
                QPointF(cx + math.cos(rad) * (knob_r - 3.5), cy - math.sin(rad) * (knob_r - 3.5)),
            )

        # Center value readout
        display_text = self._override_text if self._override_text is not None else f"{self._value}{self._suffix}"
        val_font = QFont("Segoe UI Variable Text", 12 if len(display_text) <= 4 else 9, QFont.Weight.Bold)
        p.setFont(val_font)
        p.setPen(QColor("#F9FAFB" if enabled else "#6B7280"))
        p.drawText(QRectF(cx - 28, cy - 12, 56, 24), Qt.AlignmentFlag.AlignCenter, display_text)

        # Title label underneath
        lbl_font = QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold)
        p.setFont(lbl_font)
        p.setPen(QColor("#9CA3AF" if enabled else "#5B6373"))
        p.drawText(QRectF(0, 102, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self._title)

        p.end()


class AnalogVuGauge(QWidget):
    """Compact semicircular analog VU needle gauge with clip LED and peak-hold tick."""

    def __init__(self, channel_label: str = "L", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._channel = channel_label
        self._level = 0.0
        self._peak = 0.0
        self.setFixedSize(124, 78)

    def level(self) -> float:
        return self._level

    def set_level(self, val: float) -> None:
        target = max(0.0, min(1.0, float(val)))
        # Fast attack, smooth damped needle falloff
        if target >= self._level:
            self._level = self._level + (target - self._level) * 0.72
        else:
            self._level = max(0.0, self._level * 0.82)
        if self._level >= self._peak:
            self._peak = self._level
        else:
            self._peak = max(0.0, self._peak - 0.015)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())

        # Recessed analog gauge bezel
        bezel = QRectF(2.0, 2.0, w - 4.0, h - 4.0)
        bg_grad = QLinearGradient(0, 0, 0, h)
        bg_grad.setColorAt(0.0, QColor("#0D1016"))
        bg_grad.setColorAt(1.0, QColor("#151922"))
        p.setBrush(bg_grad)
        p.setPen(QPen(QColor("#2E3545"), 1.2))
        p.drawRoundedRect(bezel, 10, 10)

        # Warm subtle glass highlight across top
        glass_grad = QLinearGradient(0, 3, 0, 28)
        glass_grad.setColorAt(0.0, QColor(255, 255, 255, 16))
        glass_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(glass_grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(bezel.adjusted(2, 2, -2, -h * 0.55), 8, 8)

        # Arc geometry: 150° (left) -> 30° (right), span = -120°
        cx = w / 2.0
        cy = h - 10.0
        r = 50.0
        arc_rect = QRectF(cx - r, cy - r, r * 2, r * 2)

        # Colored segmented scale bands (green / amber / red)
        bands = (
            (150.0, -76.0, "#10B981"),   # safe zone
            (74.0, -24.0, "#F59E0B"),    # warm zone
            (50.0, -20.0, "#EF4444"),    # hot / clip zone
        )
        for start_deg, span_deg, hex_col in bands:
            p.setPen(QPen(QColor(hex_col), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(arc_rect, int(start_deg * 16), int(span_deg * 16))

        # Tick marks
        for i in range(9):
            t = i / 8.0
            deg = 150.0 - t * 120.0
            rad = math.radians(deg)
            is_major = i in (0, 2, 4, 6, 8)
            color = "#EF4444" if t >= 0.80 else "#9CA3AF"
            p.setPen(QPen(QColor(color), 1.4 if is_major else 0.9))
            r_in = r - (8.5 if is_major else 5.5)
            r_out = r - 2.0
            p.drawLine(
                QPointF(cx + math.cos(rad) * r_in, cy - math.sin(rad) * r_in),
                QPointF(cx + math.cos(rad) * r_out, cy - math.sin(rad) * r_out),
            )

        # Peak-hold marker dot on arc
        if self._peak > 0.02:
            p_deg = 150.0 - self._peak * 120.0
            p_rad = math.radians(p_deg)
            p_col = "#EF4444" if self._peak >= 0.84 else ("#F59E0B" if self._peak >= 0.63 else "#34D399")
            p.setBrush(QColor(p_col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx + math.cos(p_rad) * r, cy - math.sin(p_rad) * r), 2.8, 2.8)

        # Channel label & tiny clip LED
        p.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
        p.setPen(QColor("#D1D5DB"))
        p.drawText(QRectF(10, 7, 18, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._channel)

        clip_on = self._level >= 0.92 or self._peak >= 0.95
        p.setBrush(QColor("#EF4444" if clip_on else "#2C1D20"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(w - 14.0, 14.0), 3.6, 3.6)

        # Live needle
        n_deg = 150.0 - self._level * 120.0
        n_rad = math.radians(n_deg)
        tip = QPointF(cx + math.cos(n_rad) * (r - 4.0), cy - math.sin(n_rad) * (r - 4.0))
        needle_color = QColor("#FCA5A5" if clip_on else "#F9FAFB")
        p.setPen(QPen(needle_color, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), tip)

        # Pivot cap
        p.setBrush(QColor("#374151"))
        p.setPen(QPen(QColor("#6B7280"), 1.0))
        p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)

        p.end()
