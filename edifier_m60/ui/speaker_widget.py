"""Compact Edifier M60 speaker-shaped floating widget view mode."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..protocol import DeviceState, EqPreset, InputSource, M60_MAX_VOLUME
from ..usb_audio import UsbAudioStatus, scalar_to_percent
from .theme import ACCENT_BLUE, create_app_icon
from .widgets.speaker_controls import AnalogVuGauge, RotaryKnob


class _CycleSwitchButton(QPushButton):
    """Tactile single-click pill switch showing tag, active value, LED dot, and cycle glyph."""

    def __init__(self, tag: str, initial_value: str = "—", led_color: str = "#6B7280", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tag = tag
        self._value = initial_value
        self._led_color = led_color
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_state(self, value: str, led_color: str | None = None) -> None:
        self._value = value
        if led_color is not None:
            self._led_color = led_color
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled

        if pressed:
            bg = QColor("#141923")
        elif hovered:
            bg = QColor("#222836")
        else:
            bg = QColor("#171B24")
        border = QColor(self._led_color if hovered else "#2F3748")
        p.setBrush(bg)
        p.setPen(QPen(border, 1.3 if hovered else 1.0))
        p.drawRoundedRect(rect, 10, 10)

        # LED dot
        dot_color = QColor(self._led_color if enabled else "#4B5563")
        if enabled:
            glow = QColor(dot_color)
            glow.setAlpha(75)
            p.setBrush(glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(18, self.height() / 2.0), 7.5, 7.5)
        p.setBrush(dot_color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(18, self.height() / 2.0), 4.0, 4.0)

        # Left tag
        p.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        p.setPen(QColor("#8B94A5" if enabled else "#4B5563"))
        p.drawText(QRectF(32, 0, 56, self.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._tag)

        # Active value centered-right
        p.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.Bold))
        p.setPen(QColor("#F3F4F6" if enabled else "#5B6373"))
        p.drawText(
            QRectF(90, 0, self.width() - 120, self.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self._value,
        )

        # Cycle glyph
        p.setFont(QFont("Segoe UI Symbol", 11, QFont.Weight.Bold))
        p.setPen(QColor("#9CA3AF" if enabled else "#4B5563"))
        p.drawText(QRectF(self.width() - 28, 0, 22, self.height()), Qt.AlignmentFlag.AlignCenter, "↻")
        p.end()


class SpeakerWidgetWindow(QWidget):
    """Frameless compact floating widget styled after an upright Edifier M60 monitor."""

    input_cycle_requested = Signal()
    eq_cycle_requested = Signal()
    hw_volume_committed = Signal(int)
    hw_mute_toggled = Signal()
    usb_volume_changed = Signal(float)
    usb_mute_toggled = Signal()
    ble_connect_clicked = Signal()
    expand_requested = Signal()
    pin_toggled = Signal(bool)
    position_changed = Signal(int, int)
    close_requested = Signal()

    WIDGET_WIDTH = 306
    WIDGET_HEIGHT = 504

    def __init__(self, always_on_top: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._always_on_top = always_on_top
        self._drag_offset: QPoint | None = None
        self._ble_connected = False
        self._ble_reconnecting = False
        self._keepalive = False
        self._led_color = "#6B7280"
        self._bit_perfect_locked = False
        self._hw_max = M60_MAX_VOLUME

        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.WIDGET_WIDTH, self.WIDGET_HEIGHT)
        self.setWindowTitle("Edifier M60 Widget")
        self.setWindowIcon(create_app_icon(ACCENT_BLUE))

        self._build_ui()

    def _build_ui(self) -> None:
        # Inner padding leaves room for cabinet bezel and bottom aluminum stand feet
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 52)
        root.setSpacing(10)

        # 1. Top touch-panel header strip
        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        self._brand_lbl = QLabel("EDIFIER M60")
        self._brand_lbl.setStyleSheet(
            "color: #E5E7EB; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; background: transparent;"
        )
        top_row.addWidget(self._brand_lbl)
        top_row.addStretch(1)

        btn_css = (
            "QPushButton { background-color: rgba(255,255,255,0.06); border: 1px solid #303748; "
            "border-radius: 7px; color: #D1D5DB; font-size: 11px; font-weight: 600; padding: 0px; }"
            "QPushButton:hover { background-color: rgba(255,255,255,0.14); color: #FFFFFF; }"
            "QPushButton:checked { background-color: rgba(59,130,246,0.30); border-color: #60A5FA; color: #FFFFFF; }"
        )

        self._pin_btn = QPushButton("📌")
        self._pin_btn.setFixedSize(26, 24)
        self._pin_btn.setCheckable(True)
        self._pin_btn.setChecked(self._always_on_top)
        self._pin_btn.setToolTip("Keep widget always on top")
        self._pin_btn.setStyleSheet(btn_css)
        self._pin_btn.toggled.connect(self._on_pin_toggled)
        top_row.addWidget(self._pin_btn)

        self._expand_btn = QPushButton("⤢")
        self._expand_btn.setFixedSize(26, 24)
        self._expand_btn.setToolTip("Switch to Full Window view")
        self._expand_btn.setStyleSheet(btn_css)
        self._expand_btn.clicked.connect(self.expand_requested.emit)
        top_row.addWidget(self._expand_btn)

        self._close_btn = QPushButton("×")
        self._close_btn.setFixedSize(26, 24)
        self._close_btn.setToolTip("Close / Hide widget")
        self._close_btn.setStyleSheet(
            "QPushButton { background-color: rgba(255,255,255,0.06); border: 1px solid #303748; "
            "border-radius: 7px; color: #D1D5DB; font-size: 14px; font-weight: 600; padding: 0px; }"
            "QPushButton:hover { background-color: rgba(239,68,68,0.45); border-color: #EF4444; color: #FFFFFF; }"
        )
        self._close_btn.clicked.connect(self.close_requested.emit)
        top_row.addWidget(self._close_btn)
        root.addLayout(top_row)

        # 2. Upper tweeter zone: twin live L & R analog VU gauges
        gauges_row = QHBoxLayout()
        gauges_row.setSpacing(8)
        gauges_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._gauge_l = AnalogVuGauge("L")
        self._gauge_r = AnalogVuGauge("R")
        gauges_row.addWidget(self._gauge_l)
        gauges_row.addWidget(self._gauge_r)
        root.addLayout(gauges_row)

        self._format_lbl = QLabel("USB-C: Checking…")
        self._format_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._format_lbl.setStyleSheet(
            "color: #9CA3AF; font-size: 10px; font-weight: 600; "
            "background-color: rgba(255,255,255,0.04); border: 1px solid #262C38; "
            "border-radius: 8px; padding: 3px 8px;"
        )
        root.addWidget(self._format_lbl)

        # 3. Mid woofer zone: dual rotary knobs (HW Amp + Windows USB-C)
        knobs_row = QHBoxLayout()
        knobs_row.setSpacing(12)
        knobs_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._hw_knob = RotaryKnob(
            title="HW VOLUME",
            minimum=0,
            maximum=M60_MAX_VOLUME,
            step=1,
            accent_color="#3B82F6",
            suffix="",
        )
        self._hw_knob.set_override_text("--")
        self._hw_knob.setEnabled(False)
        self._hw_knob.value_committed.connect(self.hw_volume_committed.emit)
        self._hw_knob.double_clicked.connect(self.hw_mute_toggled.emit)
        knobs_row.addWidget(self._hw_knob)

        self._usb_knob = RotaryKnob(
            title="USB-C VOL",
            minimum=0,
            maximum=100,
            step=4,
            accent_color="#EF4444",
            suffix="%",
        )
        self._usb_knob.set_override_text("--")
        self._usb_knob.value_changed.connect(lambda v: self.usb_volume_changed.emit(v / 100.0))
        self._usb_knob.double_clicked.connect(self.usb_mute_toggled.emit)
        knobs_row.addWidget(self._usb_knob)
        root.addLayout(knobs_row)

        # 4. Lower switch deck: single cycle switch for Input + single cycle switch for EQ Preset
        self._input_switch = _CycleSwitchButton("INPUT", "BLE Offline", "#6B7280")
        self._input_switch.setEnabled(False)
        self._input_switch.setToolTip("Click to cycle input: Bluetooth → USB-C → AUX")
        self._input_switch.clicked.connect(self.input_cycle_requested.emit)
        root.addWidget(self._input_switch)

        self._eq_switch = _CycleSwitchButton("EQ", "BLE Offline", "#6B7280")
        self._eq_switch.setEnabled(False)
        self._eq_switch.setToolTip("Click to cycle EQ: Music → Monitor → Game → Movie → Customized")
        self._eq_switch.clicked.connect(self.eq_cycle_requested.emit)
        root.addWidget(self._eq_switch)

        # 5. Bottom Bluetooth control connect button
        self._ble_btn = QPushButton("Connect BLE Control")
        self._ble_btn.setFixedHeight(38)
        self._ble_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ble_btn.clicked.connect(self.ble_connect_clicked.emit)
        root.addWidget(self._ble_btn)
        self._apply_ble_button_style()

        root.addStretch(1)

    # ------------------------------------------------------------------
    # Painting: upright Edifier M60 studio monitor silhouette
    # ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        # Angled brushed aluminum desktop stand feet (signature M60 stand)
        stand_grad = QLinearGradient(0, h - 28, 0, h - 2)
        stand_grad.setColorAt(0.0, QColor("#373E4C"))
        stand_grad.setColorAt(1.0, QColor("#1A1E26"))
        p.setBrush(stand_grad)
        p.setPen(QPen(QColor("#4B5563"), 1.0))

        left_leg = QPainterPath()
        left_leg.moveTo(42, h - 26)
        left_leg.lineTo(66, h - 26)
        left_leg.lineTo(54, h - 4)
        left_leg.lineTo(28, h - 4)
        left_leg.closeSubpath()
        p.drawPath(left_leg)

        right_leg = QPainterPath()
        right_leg.moveTo(w - 66, h - 26)
        right_leg.lineTo(w - 42, h - 26)
        right_leg.lineTo(w - 28, h - 4)
        right_leg.lineTo(w - 54, h - 4)
        right_leg.closeSubpath()
        p.drawPath(right_leg)

        # Base cross-bar shadow
        p.setBrush(QColor(0, 0, 0, 95))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(24, h - 6, w - 48, 5), 2.5, 2.5)

        # Outer speaker cabinet shell
        cab = QRectF(8.0, 4.0, w - 16.0, h - 28.0)
        cab_grad = QLinearGradient(cab.left(), cab.top(), cab.right(), cab.bottom())
        cab_grad.setColorAt(0.0, QColor("#222630"))
        cab_grad.setColorAt(0.45, QColor("#151820"))
        cab_grad.setColorAt(1.0, QColor("#0E1016"))
        p.setBrush(cab_grad)
        p.setPen(QPen(QColor("#394050"), 1.6))
        p.drawRoundedRect(cab, 24, 24)

        # Subtle chamfered front baffle recess
        baffle = cab.adjusted(8, 7, -8, -8)
        p.setBrush(QColor("#11141B"))
        p.setPen(QPen(QColor("#252B37"), 1.0))
        p.drawRoundedRect(baffle, 18, 18)

        # Top capacitive touch-panel glowing accent strip (reflects active M60 LED color)
        strip_rect = QRectF(w / 2.0 - 46, cab.top() + 1.5, 92, 3.0)
        strip_col = QColor(self._led_color)
        strip_glow = QColor(strip_col)
        strip_glow.setAlpha(95)
        p.setBrush(strip_glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(strip_rect.adjusted(-4, -1, 4, 2), 2.5, 2.5)
        p.setBrush(strip_col)
        p.drawRoundedRect(strip_rect, 1.5, 1.5)

        # Faint acoustic driver silhouette rings behind VU gauges (tweeter) and knobs (woofer)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 10), 1.0))
        p.drawEllipse(QPointF(w / 2.0, 92.0), 46.0, 46.0)
        p.drawEllipse(QPointF(w / 2.0, 224.0), 84.0, 84.0)
        p.drawEllipse(QPointF(w / 2.0, 224.0), 62.0, 62.0)

        # Bottom bezel brand stamp
        p.setFont(QFont("Segoe UI Variable Text", 7, QFont.Weight.DemiBold))
        p.setPen(QColor("#4B5563"))
        p.drawText(
            QRectF(0, cab.bottom() - 20, w, 14),
            Qt.AlignmentFlag.AlignCenter,
            "STUDIO MONITOR  •  COMPACT VIEW",
        )
        p.end()

    # ------------------------------------------------------------------
    # Window dragging & pin toggle
    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            pos = self.pos()
            self.position_changed.emit(pos.x(), pos.y())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _on_pin_toggled(self, pinned: bool) -> None:
        self.set_always_on_top(pinned)
        self.pin_toggled.emit(pinned)

    def set_always_on_top(self, pinned: bool) -> None:
        if self._always_on_top == pinned:
            return
        self._always_on_top = pinned
        was_visible = self.isVisible()
        pos = self.pos()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pinned)
        self.setWindowIcon(create_app_icon(ACCENT_BLUE))
        self.move(pos)
        if was_visible:
            self.show()
        self._pin_btn.blockSignals(True)
        self._pin_btn.setChecked(pinned)
        self._pin_btn.blockSignals(False)

    # ------------------------------------------------------------------
    # State sync methods
    # ------------------------------------------------------------------
    def _apply_ble_button_style(self) -> None:
        if self._ble_connected:
            label = "BLE Connected • Disconnect"
            self._ble_btn.setText(label)
            self._ble_btn.setStyleSheet(
                "QPushButton { background-color: #1D2A3F; border: 1px solid #3B82F6; "
                "border-radius: 10px; color: #93C5FD; font-size: 12px; font-weight: 700; }"
                "QPushButton:hover { background-color: #253652; color: #FFFFFF; }"
            )
        elif self._ble_reconnecting:
            self._ble_btn.setText("BLE Reconnecting…")
            self._ble_btn.setStyleSheet(
                "QPushButton { background-color: rgba(245,158,11,0.18); border: 1px solid #F59E0B; "
                "border-radius: 10px; color: #FCD34D; font-size: 12px; font-weight: 700; }"
                "QPushButton:hover { background-color: rgba(245,158,11,0.30); }"
            )
        else:
            self._ble_btn.setText("Connect BLE Control")
            self._ble_btn.setStyleSheet(
                "QPushButton { background-color: #3B82F6; border: 1px solid #60A5FA; "
                "border-radius: 10px; color: #FFFFFF; font-size: 12px; font-weight: 700; }"
                "QPushButton:hover { background-color: #2563EB; }"
            )

    def set_ble_connected(self, connected: bool, keepalive: bool = False) -> None:
        self._ble_connected = connected
        self._keepalive = keepalive
        if connected:
            self._ble_reconnecting = False
        self._apply_ble_button_style()

    def set_ble_reconnecting(self, reconnecting: bool) -> None:
        self._ble_reconnecting = reconnecting
        self._apply_ble_button_style()

    def update_device_state(self, state: DeviceState) -> None:
        self._ble_connected = state.connected
        self._input_switch.setEnabled(state.connected)
        self._eq_switch.setEnabled(state.connected)
        self._hw_knob.setEnabled(state.connected)

        if not state.connected:
            self._led_color = "#6B7280"
            self._hw_knob.set_override_text("--")
            self._input_switch.set_state("BLE Offline", "#6B7280")
            self._eq_switch.set_state("BLE Offline", "#6B7280")
            self._apply_ble_button_style()
            self.update()
            return

        if state.input_source is not None:
            self._led_color = state.input_source.led_color
            self._input_switch.set_state(state.input_source.label, state.input_source.led_color)
        else:
            self._led_color = "#3B82F6"
            self._input_switch.set_state("Unknown", "#3B82F6")

        self._hw_max = state.max_volume or M60_MAX_VOLUME
        self._hw_knob.set_range(0, self._hw_max)
        if state.volume is not None:
            self._hw_knob.set_value(state.volume)
            self._hw_knob.set_override_text("MUTE" if state.volume == 0 else None)
        else:
            self._hw_knob.set_override_text("--")

        if state.eq_preset is not None:
            self._eq_switch.set_state(state.eq_preset.label, "#8B5CF6")
        else:
            self._eq_switch.set_state("Unknown", "#8B5CF6")

        self._apply_ble_button_style()
        self.update()

    def update_usb_status(self, status: UsbAudioStatus, bit_perfect_locked: bool) -> None:
        self._bit_perfect_locked = bit_perfect_locked
        if not status.connected:
            self._usb_knob.setEnabled(False)
            self._usb_knob.set_override_text("--")
            self._format_lbl.setText("Audio Endpoint: Not Found")
            self._gauge_l.set_level(0.0)
            self._gauge_r.set_level(0.0)
            return

        prefix = "BT Audio" if status.transport == "Bluetooth" else "USB-C"
        tag = status.format_label if status.sample_rate > 0 else "Connected"
        self._format_lbl.setText(f"{prefix}  •  {tag}")

        self._usb_knob.setEnabled(not bit_perfect_locked)
        pct = scalar_to_percent(status.volume_scalar)
        self._usb_knob.set_value(pct)
        if bit_perfect_locked:
            self._usb_knob.set_override_text("LOCK")
        elif status.muted:
            self._usb_knob.set_override_text("MUTE")
        else:
            self._usb_knob.set_override_text(None)

        self._gauge_l.set_level(status.peak_left)
        self._gauge_r.set_level(status.peak_right)

    def update_levels_only(self, left: float, right: float) -> None:
        self._gauge_l.set_level(left)
        self._gauge_r.set_level(right)
