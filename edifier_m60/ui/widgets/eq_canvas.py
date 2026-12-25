"""Interactive QPainter 6-band frequency-response EQ curve editor."""

from __future__ import annotations

import math
from typing import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...protocol import CUSTOM_EQ_BAND_COUNT, DEFAULT_EQ_BAND_FREQS, format_freq_label

MIN_DB = -3.0
MAX_DB = 3.0
MIN_FREQ = 40.0
MAX_FREQ = 22000.0


class EqCanvas(QWidget):
    """Draggable 6-band parametric-style curve editor snapped to 0.5 dB steps."""

    band_changed = Signal(int, float)    # live drag update
    band_committed = Signal(int, float)  # mouse release

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._freqs: list[int] = list(DEFAULT_EQ_BAND_FREQS)
        self._gains: list[float] = [0.0] * CUSTOM_EQ_BAND_COUNT
        self._drag_index: int = -1
        self._hover_index: int = -1
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMouseTracking(True)

    def set_bands(self, freqs: Sequence[int], gains_db: Sequence[float]) -> None:
        if len(freqs) == CUSTOM_EQ_BAND_COUNT:
            self._freqs = [max(20, min(20000, int(f))) for f in freqs]
        if len(gains_db) == CUSTOM_EQ_BAND_COUNT:
            self._gains = [max(MIN_DB, min(MAX_DB, round(float(g) * 2.0) / 2.0)) for g in gains_db]
        self.update()

    def set_band_gain(self, index: int, gain_db: float) -> None:
        if 0 <= index < CUSTOM_EQ_BAND_COUNT:
            self._gains[index] = max(MIN_DB, min(MAX_DB, round(gain_db * 2.0) / 2.0))
            self.update()

    def gains(self) -> list[float]:
        return list(self._gains)

    def _plot_rect(self) -> QRectF:
        return QRectF(48.0, 20.0, max(100.0, self.width() - 72.0), max(80.0, self.height() - 48.0))

    def _freq_to_x(self, freq: float, rect: QRectF) -> float:
        f = max(MIN_FREQ, min(MAX_FREQ, float(freq)))
        t = (math.log10(f) - math.log10(MIN_FREQ)) / (math.log10(MAX_FREQ) - math.log10(MIN_FREQ))
        return rect.left() + t * rect.width()

    def _db_to_y(self, db: float, rect: QRectF) -> float:
        clamped = max(MIN_DB, min(MAX_DB, db))
        t = (MAX_DB - clamped) / (MAX_DB - MIN_DB)
        return rect.top() + t * rect.height()

    def _y_to_db(self, y: float, rect: QRectF) -> float:
        t = (y - rect.top()) / max(1.0, rect.height())
        db = MAX_DB - t * (MAX_DB - MIN_DB)
        snapped = round(db * 2.0) / 2.0
        return max(MIN_DB, min(MAX_DB, snapped))

    def _handle_points(self, rect: QRectF) -> list[QPointF]:
        return [
            QPointF(self._freq_to_x(self._freqs[i], rect), self._db_to_y(self._gains[i], rect))
            for i in range(CUSTOM_EQ_BAND_COUNT)
        ]

    def _hit_test(self, pos: QPointF) -> int:
        rect = self._plot_rect()
        for i, pt in enumerate(self._handle_points(rect)):
            if (pt - pos).manhattanLength() <= 20:
                return i
        return -1

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_test(event.position())
            if idx >= 0:
                self._drag_index = idx
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position()
        if self._drag_index >= 0:
            rect = self._plot_rect()
            new_db = self._y_to_db(pos.y(), rect)
            if new_db != self._gains[self._drag_index]:
                self._gains[self._drag_index] = new_db
                self.band_changed.emit(self._drag_index, new_db)
                self.update()
        else:
            hit = self._hit_test(pos) if self.isEnabled() else -1
            if hit != self._hover_index:
                self._hover_index = hit
                self.setCursor(
                    Qt.CursorShape.OpenHandCursor if hit >= 0 else Qt.CursorShape.ArrowCursor
                )
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_index >= 0 and event.button() == Qt.MouseButton.LeftButton:
            idx = self._drag_index
            gain = self._gains[idx]
            self._drag_index = -1
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.band_committed.emit(idx, gain)
            self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self._plot_rect()

        # Subtle plot background
        p.setBrush(QColor("#13161D"))
        p.setPen(QPen(QColor("#252A36"), 1.0))
        p.drawRoundedRect(rect.adjusted(-6, -6, 6, 6), 10, 10)

        # Horizontal dB grid lines
        font = QFont("Segoe UI", 9)
        p.setFont(font)
        for db in (3.0, 1.5, 0.0, -1.5, -3.0):
            y = self._db_to_y(db, rect)
            is_zero = abs(db) < 0.001
            pen = QPen(QColor("#3E4759" if is_zero else "#222733"), 1.3 if is_zero else 1.0)
            if not is_zero:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

            p.setPen(QColor("#9CA3AF" if is_zero else "#6B7280"))
            label = f"{db:+.1f}" if not is_zero else "0.0"
            p.drawText(QRectF(0, y - 9, rect.left() - 10, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        # Vertical frequency grid lines
        points = self._handle_points(rect)
        for i, pt in enumerate(points):
            p.setPen(QPen(QColor("#222733"), 1.0, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(pt.x(), rect.top()), QPointF(pt.x(), rect.bottom()))
            p.setPen(QColor("#9CA3AF"))
            freq_label = format_freq_label(self._freqs[i])
            p.drawText(
                QRectF(pt.x() - 28, rect.bottom() + 8, 56, 18),
                Qt.AlignmentFlag.AlignCenter,
                freq_label,
            )

        # Build smooth Catmull-Rom-like cubic path
        if len(points) >= 2:
            zero_y = self._db_to_y(0.0, rect)
            extended = [QPointF(rect.left(), points[0].y())] + points + [QPointF(rect.right(), points[-1].y())]

            curve = QPainterPath(extended[0])
            for i in range(len(extended) - 1):
                p0 = extended[max(0, i - 1)]
                p1 = extended[i]
                p2 = extended[i + 1]
                p3 = extended[min(len(extended) - 1, i + 2)]
                cp1 = QPointF(p1.x() + (p2.x() - p0.x()) / 6.0, p1.y() + (p2.y() - p0.y()) / 6.0)
                cp2 = QPointF(p2.x() - (p3.x() - p1.x()) / 6.0, p2.y() - (p3.y() - p1.y()) / 6.0)
                curve.cubicTo(cp1, cp2, p2)

            # Area fill relative to 0 dB line
            fill_path = QPainterPath(curve)
            fill_path.lineTo(rect.right(), zero_y)
            fill_path.lineTo(rect.left(), zero_y)
            fill_path.closeSubpath()

            grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            grad.setColorAt(0.0, QColor(59, 130, 246, 95))
            grad.setColorAt(0.5, QColor(59, 130, 246, 18))
            grad.setColorAt(1.0, QColor(59, 130, 246, 65))
            p.fillPath(fill_path, grad)

            # Stroke curve
            stroke_color = QColor("#60A5FA") if self.isEnabled() else QColor("#4B5563")
            p.setPen(QPen(stroke_color, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(curve)

        # Draw handles
        for i, pt in enumerate(points):
            active = i == self._drag_index or i == self._hover_index
            if active:
                p.setBrush(QColor(59, 130, 246, 70))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(pt, 15, 15)

            radius = 8 if active else 6.5
            fill = QColor("#FFFFFF") if self.isEnabled() else QColor("#6B7280")
            ring = QColor("#3B82F6") if self.isEnabled() else QColor("#374151")
            p.setBrush(fill)
            p.setPen(QPen(ring, 2.5))
            p.drawEllipse(pt, radius, radius)

            if active:
                txt = f"{self._gains[i]:+.1f} dB"
                pill_w, pill_h = 58.0, 22.0
                px = max(rect.left(), min(rect.right() - pill_w, pt.x() - pill_w / 2.0))
                py = pt.y() - 34.0 if pt.y() > rect.top() + 34.0 else pt.y() + 14.0
                pill_rect = QRectF(px, py, pill_w, pill_h)
                p.setBrush(QColor("#1F2937"))
                p.setPen(QPen(QColor("#3B82F6"), 1.0))
                p.drawRoundedRect(pill_rect, 6, 6)
                p.setPen(QColor("#F9FAFB"))
                p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, txt)

        p.end()
