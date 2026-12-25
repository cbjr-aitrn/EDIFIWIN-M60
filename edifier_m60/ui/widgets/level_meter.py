"""Dual-channel stereo L/R VU peak meter with decaying peak hold."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget


class StereoLevelMeter(QWidget):
    """Horizontal stereo peak VU meter (Left / Right) with peak hold markers."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._left = 0.0
        self._right = 0.0
        self._left_hold = 0.0
        self._right_hold = 0.0
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_levels(self, left: float, right: float) -> None:
        l_val = max(0.0, min(1.0, float(left)))
        r_val = max(0.0, min(1.0, float(right)))
        # Smooth falloff
        self._left = max(l_val, self._left * 0.80)
        self._right = max(r_val, self._right * 0.80)
        if self._left >= self._left_hold:
            self._left_hold = self._left
        else:
            self._left_hold = max(0.0, self._left_hold - 0.018)
        if self._right >= self._right_hold:
            self._right_hold = self._right
        else:
            self._right_hold = max(0.0, self._right_hold - 0.018)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        label_w = 22.0
        bar_x = label_w + 4.0
        bar_w = max(20.0, w - bar_x - 4.0)
        bar_h = 13.0

        grad = QLinearGradient(bar_x, 0, bar_x + bar_w, 0)
        grad.setColorAt(0.0, QColor("#10B981"))
        grad.setColorAt(0.65, QColor("#22C55E"))
        grad.setColorAt(0.84, QColor("#F59E0B"))
        grad.setColorAt(1.0, QColor("#EF4444"))

        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        rows = [("L", self._left, self._left_hold, 4.0), ("R", self._right, self._right_hold, 23.0)]
        for ch_name, val, hold, y in rows:
            p.setPen(QColor("#9CA3AF"))
            p.drawText(QRectF(0, y, label_w, bar_h), Qt.AlignmentFlag.AlignCenter, ch_name)

            bg_rect = QRectF(bar_x, y, bar_w, bar_h)
            p.setBrush(QColor("#14171D"))
            p.setPen(QColor("#262B36"))
            p.drawRoundedRect(bg_rect, 4, 4)

            if val > 0.005:
                fill_w = max(4.0, bar_w * val)
                p.setBrush(grad)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(QRectF(bar_x + 1, y + 1, max(2.0, fill_w - 2), bar_h - 2), 3, 3)

            if hold > 0.015:
                hx = bar_x + bar_w * hold
                p.setBrush(QColor("#F9FAFB"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRect(QRectF(min(bar_x + bar_w - 2, hx), y + 1, 2.0, bar_h - 2))

        # Scale ticks
        p.setFont(QFont("Segoe UI", 8))
        p.setPen(QColor("#6B7280"))
        for frac, txt in ((0.0, "-60"), (0.25, "-24"), (0.5, "-12"), (0.75, "-6"), (1.0, "0 dB")):
            tx = bar_x + bar_w * frac
            if frac == 0.0:
                align = Qt.AlignmentFlag.AlignLeft
                tx_rect = QRectF(tx, 40, 36, 14)
            elif frac == 1.0:
                align = Qt.AlignmentFlag.AlignRight
                tx_rect = QRectF(tx - 40, 40, 40, 14)
            else:
                align = Qt.AlignmentFlag.AlignCenter
                tx_rect = QRectF(tx - 18, 40, 36, 14)
            p.drawText(tx_rect, align | Qt.AlignmentFlag.AlignVCenter, txt)

        p.end()
