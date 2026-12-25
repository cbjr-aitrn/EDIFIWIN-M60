"""Overview / Dashboard page combining USB-C WASAPI and BLE hardware controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...protocol import DeviceState, EqPreset, InputSource, M60_MAX_VOLUME, MediaAction
from ...usb_audio import UsbAudioStatus, scalar_to_percent
from ..widgets.cards import FluentCard, SegmentedButtonGroup, ToggleSwitch
from ..widgets.level_meter import StereoLevelMeter


class DashboardPage(QWidget):
    input_selected = Signal(object)       # InputSource
    hw_volume_changed = Signal(int)       # 0..16
    hw_mute_toggled = Signal()
    usb_volume_changed = Signal(float)    # 0.0..1.0
    usb_mute_toggled = Signal()
    bit_perfect_toggled = Signal(bool)
    eq_preset_selected = Signal(object)   # EqPreset
    media_action_clicked = Signal(object) # MediaAction
    quick_connect_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hw_max = M60_MAX_VOLUME
        self._hw_vol = 0
        self._ble_connected = False
        self._active_input: InputSource | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        # Page heading
        title = QLabel("Overview")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Live hardware controls, dual volume sync, stereo metering, and quick presets.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # 1. Input source selector card
        self._source_card = FluentCard(
            "Input Source",
            "Matches the front LED indicator on your Edifier M60 (Blue = BT, Red = USB-C, Green = AUX).",
        )
        self._ble_hint_btn = QPushButton("Connect BLE to switch inputs")
        self._ble_hint_btn.clicked.connect(self.quick_connect_clicked.emit)
        self._source_card.add_header_widget(self._ble_hint_btn)

        src_row = QHBoxLayout()
        src_row.setSpacing(12)
        self._source_buttons: dict[InputSource, QPushButton] = {}
        for src, desc in (
            (InputSource.BLUETOOTH, "Wireless • LDAC / SBC / AAC"),
            (InputSource.USB, "Digital • Up to 24-bit / 96 kHz"),
            (InputSource.AUX, "Analog • 3.5 mm Line Input"),
        ):
            btn = QPushButton(f"●  {src.label}\n{desc}")
            btn.setObjectName("SourceCardButton")
            btn.setMinimumHeight(64)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, s=src: self.input_selected.emit(s))
            src_row.addWidget(btn)
            self._source_buttons[src] = btn
        self._source_card.body.addLayout(src_row)
        root.addWidget(self._source_card)

        # 2. Dual Volume Grid
        vol_grid = QGridLayout()
        vol_grid.setSpacing(14)

        # Speaker Hardware Volume (BLE 0-16)
        hw_card = FluentCard("Speaker Hardware Volume", "Amplifier gain over BLE (0–16 steps)")
        self._hw_vol_label = QLabel("-- / 16")
        self._hw_vol_label.setObjectName("MetricValue")
        hw_card.add_header_widget(self._hw_vol_label)

        hw_ctrl = QHBoxLayout()
        hw_ctrl.setSpacing(10)
        self._hw_minus_btn = QPushButton("−")
        self._hw_minus_btn.setObjectName("IconRoundButton")
        self._hw_minus_btn.clicked.connect(lambda: self.hw_volume_changed.emit(max(0, self._hw_vol - 1)))
        hw_ctrl.addWidget(self._hw_minus_btn)

        self._hw_slider = QSlider(Qt.Orientation.Horizontal)
        self._hw_slider.setRange(0, M60_MAX_VOLUME)
        self._hw_slider.setTickInterval(1)
        self._hw_slider.valueChanged.connect(self._on_hw_slider_changed)
        hw_ctrl.addWidget(self._hw_slider, 1)

        self._hw_plus_btn = QPushButton("+")
        self._hw_plus_btn.setObjectName("IconRoundButton")
        self._hw_plus_btn.clicked.connect(
            lambda: self.hw_volume_changed.emit(min(self._hw_max, self._hw_vol + 1))
        )
        hw_ctrl.addWidget(self._hw_plus_btn)

        self._hw_mute_btn = QPushButton("Mute")
        self._hw_mute_btn.setMinimumWidth(72)
        self._hw_mute_btn.clicked.connect(self.hw_mute_toggled.emit)
        hw_ctrl.addWidget(self._hw_mute_btn)

        hw_card.body.addLayout(hw_ctrl)
        self._hw_note = QLabel("Connect BLE to control the speaker's internal amplifier volume.")
        self._hw_note.setObjectName("CardSubtitle")
        hw_card.body.addWidget(self._hw_note)
        vol_grid.addWidget(hw_card, 0, 0)

        # Windows USB-C Volume (WASAPI 0-100%)
        self._usb_card = FluentCard("Windows Audio Volume", "OS endpoint level via WASAPI")
        self._usb_vol_label = QLabel("-- %")
        self._usb_vol_label.setObjectName("MetricValue")
        self._usb_card.add_header_widget(self._usb_vol_label)

        usb_ctrl = QHBoxLayout()
        usb_ctrl.setSpacing(10)
        self._usb_minus_btn = QPushButton("−")
        self._usb_minus_btn.setObjectName("IconRoundButton")
        self._usb_minus_btn.clicked.connect(lambda: self._step_usb_slider(-4))
        usb_ctrl.addWidget(self._usb_minus_btn)

        self._usb_slider = QSlider(Qt.Orientation.Horizontal)
        self._usb_slider.setRange(0, 100)
        self._usb_slider.valueChanged.connect(self._on_usb_slider_changed)
        usb_ctrl.addWidget(self._usb_slider, 1)

        self._usb_plus_btn = QPushButton("+")
        self._usb_plus_btn.setObjectName("IconRoundButton")
        self._usb_plus_btn.clicked.connect(lambda: self._step_usb_slider(4))
        usb_ctrl.addWidget(self._usb_plus_btn)

        self._usb_mute_btn = QPushButton("Mute")
        self._usb_mute_btn.setMinimumWidth(72)
        self._usb_mute_btn.clicked.connect(self.usb_mute_toggled.emit)
        usb_ctrl.addWidget(self._usb_mute_btn)
        self._usb_card.body.addLayout(usb_ctrl)

        bp_row = QHBoxLayout()
        bp_label = QLabel("Bit-Perfect Lock (hold Windows USB volume at 100%)")
        bp_label.setObjectName("CardSubtitle")
        bp_row.addWidget(bp_label, 1)
        self._bit_perfect_toggle = ToggleSwitch(False)
        self._bit_perfect_toggle.toggled.connect(self.bit_perfect_toggled.emit)
        bp_row.addWidget(self._bit_perfect_toggle)
        self._usb_card.body.addLayout(bp_row)
        vol_grid.addWidget(self._usb_card, 0, 1)

        root.addLayout(vol_grid)

        # 3. Live Stereo Meter & Format Card
        meter_card = FluentCard("Live Output Monitor", "Real-time WASAPI stereo peak levels on USB-C")
        self._hires_badge = QLabel("USB Disconnected")
        self._hires_badge.setObjectName("BadgePill")
        meter_card.add_header_widget(self._hires_badge)
        self._decode_badge = QLabel("")
        self._decode_badge.setObjectName("BadgePill")
        self._decode_badge.setVisible(False)
        meter_card.add_header_widget(self._decode_badge)

        self._level_meter = StereoLevelMeter()
        meter_card.body.addWidget(self._level_meter)
        self._format_detail = QLabel("Endpoint: Not detected")
        self._format_detail.setObjectName("CardSubtitle")
        meter_card.body.addWidget(self._format_detail)
        root.addWidget(meter_card)

        # 4. Bottom row: Quick EQ + Media Controls
        bottom_grid = QGridLayout()
        bottom_grid.setSpacing(14)

        eq_card = FluentCard("Sound Mode / EQ Preset", "Switch DSP profiles stored on the M60")
        self._eq_group = SegmentedButtonGroup([(p.label, p) for p in EqPreset])
        self._eq_group.selection_changed.connect(lambda p: self.eq_preset_selected.emit(p))
        eq_card.body.addWidget(self._eq_group)
        bottom_grid.addWidget(eq_card, 0, 0)

        media_card = FluentCard("Media Transport", "Routes via BLE AVRCP on Bluetooth or Windows media keys on USB-C")
        m_row = QHBoxLayout()
        m_row.setSpacing(8)
        for label, action in (
            ("⏮  Prev", MediaAction.PREVIOUS),
            ("▶  Play", MediaAction.PLAY),
            ("⏸  Pause", MediaAction.PAUSE),
            ("⏭  Next", MediaAction.NEXT),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c, a=action: self.media_action_clicked.emit(a))
            m_row.addWidget(btn)
        media_card.body.addLayout(m_row)
        bottom_grid.addWidget(media_card, 0, 1)

        root.addLayout(bottom_grid)
        root.addStretch(1)

        self._apply_ble_enabled(False)

    def _on_hw_slider_changed(self, value: int) -> None:
        self._hw_vol = value
        self._hw_vol_label.setText(f"{value} / {self._hw_max}")
        self.hw_volume_changed.emit(value)

    def _step_usb_slider(self, delta: int) -> None:
        if not self._usb_slider.isEnabled():
            return
        target = max(0, min(100, self._usb_slider.value() + delta))
        self._usb_slider.setValue(target)

    def _on_usb_slider_changed(self, value: int) -> None:
        self._usb_vol_label.setText(f"{value} %")
        self.usb_volume_changed.emit(value / 100.0)

    def _apply_ble_enabled(self, enabled: bool) -> None:
        self._ble_connected = enabled
        self._ble_hint_btn.setVisible(not enabled)
        for btn in self._source_buttons.values():
            btn.setEnabled(enabled)
        self._hw_slider.setEnabled(enabled)
        self._hw_minus_btn.setEnabled(enabled)
        self._hw_plus_btn.setEnabled(enabled)
        self._hw_mute_btn.setEnabled(enabled)
        self._eq_group.setEnabled(enabled)
        if not enabled:
            self._hw_vol_label.setText("-- / 16")
            self._hw_note.setText(
                "M60 USB-C has audio + input-only HID, so EQ/input/light/0–16 amp controls use BLE. "
                "Windows USB-C volume, hotkeys, L/R balance & per-app mixer work anytime."
            )
            self._hw_note.setWordWrap(True)
            self._update_source_styles(None)
        else:
            self._hw_note.setText("Direct hardware gain — zero bit-depth loss when USB volume is locked at 100%.")

    def _update_source_styles(self, active: InputSource | None) -> None:
        self._active_input = active
        for src, btn in self._source_buttons.items():
            color = src.led_color
            if src == active:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: #1F2735; border: 2px solid {color}; "
                    f"border-radius: 10px; padding: 12px 14px; color: #FFFFFF; font-weight: 700; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: #151820; border: 1px solid #282D38; "
                    f"border-radius: 10px; padding: 12px 14px; color: #9CA3AF; font-weight: 600; }}"
                    f"QPushButton:hover {{ background-color: #1E232E; color: #F3F4F6; border-color: {color}; }}"
                    f"QPushButton:disabled {{ color: #4B5563; background-color: #14171D; }}"
                )

    def set_bit_perfect_checked(self, checked: bool) -> None:
        self._bit_perfect_toggle.setChecked(checked, animate=False)
        self._usb_slider.setEnabled(not checked)
        self._usb_minus_btn.setEnabled(not checked)
        self._usb_plus_btn.setEnabled(not checked)

    def update_device_state(self, state: DeviceState) -> None:
        self._apply_ble_enabled(state.connected)
        if not state.connected:
            self._decode_badge.setVisible(False)
            return

        self._update_source_styles(state.input_source)
        self._hw_max = state.max_volume or M60_MAX_VOLUME
        self._hw_slider.blockSignals(True)
        self._hw_slider.setRange(0, self._hw_max)
        if state.volume is not None:
            self._hw_vol = state.volume
            self._hw_slider.setValue(state.volume)
            self._hw_vol_label.setText(f"{state.volume} / {self._hw_max}")
            self._hw_mute_btn.setText("Unmute" if state.volume == 0 else "Mute")
        self._hw_slider.blockSignals(False)

        if state.eq_preset is not None:
            self._eq_group.set_value(state.eq_preset)

        if state.audio_decoding is not None:
            self._decode_badge.setVisible(True)
            self._decode_badge.setText(state.audio_decoding.label)
            self._decode_badge.setObjectName("BadgeHiRes" if state.audio_decoding.is_hires else "BadgePill")
            self._decode_badge.style().unpolish(self._decode_badge)
            self._decode_badge.style().polish(self._decode_badge)
        else:
            self._decode_badge.setVisible(False)

    def update_usb_status(self, status: UsbAudioStatus, bit_perfect_locked: bool) -> None:
        if not status.connected:
            self._usb_vol_label.setText("-- %")
            self._usb_slider.setEnabled(False)
            self._usb_minus_btn.setEnabled(False)
            self._usb_plus_btn.setEnabled(False)
            self._usb_mute_btn.setEnabled(False)
            self._hires_badge.setText("USB Disconnected")
            self._hires_badge.setObjectName("BadgePill")
            self._hires_badge.style().unpolish(self._hires_badge)
            self._hires_badge.style().polish(self._hires_badge)
            self._format_detail.setText("Endpoint: Connect the Edifier M60 via USB-C")
            self._level_meter.set_levels(0.0, 0.0)
            return

        if status.transport == "USB-C":
            self._usb_card.title_label.setText("Windows USB-C Volume")
            if self._usb_card.subtitle_label is not None:
                self._usb_card.subtitle_label.setText("Direct USB-C endpoint level via WASAPI")
        elif status.transport == "Bluetooth":
            self._usb_card.title_label.setText("Windows Bluetooth Volume")
            if self._usb_card.subtitle_label is not None:
                self._usb_card.subtitle_label.setText("Bluetooth A2DP endpoint level via WASAPI")

        self._usb_slider.setEnabled(not bit_perfect_locked)
        self._usb_minus_btn.setEnabled(not bit_perfect_locked)
        self._usb_plus_btn.setEnabled(not bit_perfect_locked)
        self._usb_mute_btn.setEnabled(True)
        pct = scalar_to_percent(status.volume_scalar)
        self._usb_slider.blockSignals(True)
        self._usb_slider.setValue(pct)
        self._usb_slider.blockSignals(False)
        self._usb_vol_label.setText("MUTED" if status.muted else f"{pct} %")
        self._usb_mute_btn.setText("Unmute" if status.muted else "Mute")

        badge_text = ("Hi-Res • " if status.is_hires else "") + status.format_label
        self._hires_badge.setText(badge_text)
        self._hires_badge.setObjectName("BadgeHiRes" if status.is_hires else "BadgePill")
        self._hires_badge.style().unpolish(self._hires_badge)
        self._hires_badge.style().polish(self._hires_badge)

        default_tag = "Default Playback Device" if status.is_default else "Connected (not default)"
        self._format_detail.setText(
            f"{status.device_name}  •  {default_tag}  •  {status.volume_db:+.1f} dB"
        )
        self._level_meter.set_levels(status.peak_left, status.peak_right)

    def update_levels_only(self, left: float, right: float) -> None:
        self._level_meter.set_levels(left, right)
