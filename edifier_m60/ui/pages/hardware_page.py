"""Hardware & Settings page: Smart Light, Prompt Tone, LDAC Codec, and Windows integration."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ...config import AppConfig
from ...hotkeys import HOTKEY_DESCRIPTIONS
from ...protocol import (
    DeviceState,
    LdacMode,
    SmartLightSensitivity,
    SmartLightTimer,
)
from ..widgets.cards import FluentCard, SegmentedButtonGroup, ToggleSwitch


class HardwarePage(QWidget):
    smart_light_changed = Signal(object, object)  # SmartLightTimer, SmartLightSensitivity
    prompt_tone_toggled = Signal(bool)
    ldac_selected = Signal(object)                # LdacMode
    autostart_toggled = Signal(bool)
    minimize_to_tray_toggled = Signal(bool)
    auto_connect_toggled = Signal(bool)
    keepalive_toggled = Signal(bool)
    auto_reconnect_toggled = Signal(bool)
    hotkeys_toggled = Signal(bool)

    def __init__(
        self,
        config: AppConfig,
        autostart_enabled: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._current_timer = SmartLightTimer.SEC_10
        self._current_sens = SmartLightSensitivity.GENERAL
        self._current_ldac: LdacMode | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Hardware & Settings")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Smart touch panel illumination, prompt tones, LDAC codec, and Windows 11 integration.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Smart Touch Panel Lighting
        light_card = FluentCard(
            "Smart Touch Panel Lighting (0x84 / 0x85)",
            "Controls the capacitive top panel auto-off timer and proximity wake sensitivity. "
            "Note: Sensitivity resets to High after a power cycle or LDAC change on firmware 2.4.1.",
        )
        timer_row = QHBoxLayout()
        timer_lbl = QLabel("Auto-Off Timer")
        timer_lbl.setMinimumWidth(140)
        timer_row.addWidget(timer_lbl)
        self._timer_group = SegmentedButtonGroup([(t.label, t) for t in SmartLightTimer])
        self._timer_group.selection_changed.connect(self._on_timer_changed)
        timer_row.addWidget(self._timer_group)
        timer_row.addStretch(1)
        light_card.body.addLayout(timer_row)

        sens_row = QHBoxLayout()
        sens_lbl = QLabel("Proximity Sensitivity")
        sens_lbl.setMinimumWidth(140)
        sens_row.addWidget(sens_lbl)
        self._sens_group = SegmentedButtonGroup([(s.label, s) for s in SmartLightSensitivity])
        self._sens_group.selection_changed.connect(self._on_sens_changed)
        sens_row.addWidget(self._sens_group)
        sens_row.addStretch(1)
        light_card.body.addLayout(sens_row)
        root.addWidget(light_card)

        # Prompt Tone + LDAC
        audio_hw_grid = QGridLayout()
        audio_hw_grid.setSpacing(14)

        tone_card = FluentCard(
            "System Feedback (0x86 / 0x87)",
            "Toggle the audible Bluetooth connection prompt tone.",
        )
        tone_row = QHBoxLayout()
        tone_row.addWidget(QLabel("Bluetooth Connection Prompt Tone"), 1)
        self._tone_toggle = ToggleSwitch(True)
        self._tone_toggle.toggled.connect(self.prompt_tone_toggled.emit)
        tone_row.addWidget(self._tone_toggle)
        tone_card.body.addLayout(tone_row)
        audio_hw_grid.addWidget(tone_card, 0, 0)

        codec_card = FluentCard(
            "Bluetooth Codec / LDAC (0x48 / 0x49)",
            "Changing LDAC while connected via Bluetooth may briefly restart the BT/BLE link.",
        )
        self._ldac_group = SegmentedButtonGroup([(m.label, m) for m in LdacMode])
        self._ldac_group.selection_changed.connect(self._on_ldac_clicked)
        codec_card.body.addWidget(self._ldac_group)
        self._decode_label = QLabel("Live Decoding Status (0x68): —")
        self._decode_label.setObjectName("CardSubtitle")
        codec_card.body.addWidget(self._decode_label)
        audio_hw_grid.addWidget(codec_card, 0, 1)

        root.addLayout(audio_hw_grid)

        # Desktop Integration & BLE Reliability
        desk_card = FluentCard("BLE Reliability & Windows 11 Integration")
        self._keepalive_toggle = self._add_toggle_row(
            desk_card.body,
            f"BLE Keep-Alive Heartbeat (every {config.ble_keepalive_interval_sec} s)",
            "Sends a gentle read-only poll while idle to keep BLE active in USB-C mode. "
            "Tip: disable 'Allow the computer to turn off this device to save power' on your PC's "
            "Bluetooth adapter in Device Manager.",
            config.ble_keepalive_enabled,
            self.keepalive_toggled.emit,
        )
        self._reconnect_toggle = self._add_toggle_row(
            desk_card.body,
            "Auto-Reconnect BLE (Experimental, up to 3 retries)",
            "Optional bounded reconnect (10/20/30 s) if BLE drops. Leave OFF if background retries destabilize Bluetooth.",
            config.ble_auto_reconnect,
            self.auto_reconnect_toggled.emit,
        )
        self._autostart_toggle = self._add_toggle_row(
            desk_card.body,
            "Start with Windows (minimized to tray)",
            "Adds EdifierM60Control to HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.",
            autostart_enabled,
            self.autostart_toggled.emit,
        )
        self._tray_toggle = self._add_toggle_row(
            desk_card.body,
            "Minimize to System Tray on Close",
            "Keep running in the background for quick tray volume & input switching.",
            config.minimize_to_tray,
            self.minimize_to_tray_toggled.emit,
        )
        self._autoconn_toggle = self._add_toggle_row(
            desk_card.body,
            "Auto-Connect Last BLE Speaker on Launch",
            "Automatically attempts to reconnect to the last paired M60 BLE address.",
            config.auto_connect_ble,
            self.auto_connect_toggled.emit,
        )
        self._hotkeys_toggle = self._add_toggle_row(
            desk_card.body,
            "Enable Global Keyboard Hotkeys",
            "Control hardware speaker volume and switch inputs from any Windows app.",
            config.global_hotkeys_enabled,
            self.hotkeys_toggled.emit,
        )
        root.addWidget(desk_card)

        # Hotkey legend card
        hk_card = FluentCard("Global Hotkey Reference")
        hk_grid = QGridLayout()
        hk_grid.setSpacing(8)
        for idx, (combo, desc) in enumerate(HOTKEY_DESCRIPTIONS):
            row = idx // 2
            col = (idx % 2) * 2
            pill = QLabel(combo)
            pill.setObjectName("BadgePill")
            hk_grid.addWidget(pill, row, col)
            hk_grid.addWidget(QLabel(desc), row, col + 1)
        hk_card.body.addLayout(hk_grid)
        root.addWidget(hk_card)

        root.addStretch(1)
        self._set_ble_enabled(False)

    def _add_toggle_row(self, parent_layout: QVBoxLayout, title: str, desc: str, checked: bool, cb) -> ToggleSwitch:
        row = QHBoxLayout()
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 500;")
        d = QLabel(desc)
        d.setObjectName("CardSubtitle")
        text_col.addWidget(t)
        text_col.addWidget(d)
        row.addLayout(text_col, 1)
        sw = ToggleSwitch(checked)
        sw.toggled.connect(cb)
        row.addWidget(sw)
        parent_layout.addLayout(row)
        return sw

    def _set_ble_enabled(self, enabled: bool) -> None:
        self._timer_group.setEnabled(enabled)
        self._sens_group.setEnabled(enabled)
        self._tone_toggle.setEnabled(enabled)
        self._ldac_group.setEnabled(enabled)

    def _on_timer_changed(self, timer: SmartLightTimer) -> None:
        self._current_timer = timer
        self.smart_light_changed.emit(self._current_timer, self._current_sens)

    def _on_sens_changed(self, sens: SmartLightSensitivity) -> None:
        self._current_sens = sens
        self.smart_light_changed.emit(self._current_timer, self._current_sens)

    def _on_ldac_clicked(self, mode: LdacMode) -> None:
        if mode == self._current_ldac:
            return
        res = QMessageBox.question(
            self,
            "Change LDAC Codec Preference?",
            f"Switch LDAC preference to '{mode.label}'?\n\n"
            "On Edifier M60, writing 0x49 in Bluetooth mode can temporarily drop both Classic BT "
            "and BLE links and may reset smart-light sensitivity to High.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.ldac_selected.emit(mode)
        else:
            self._ldac_group.set_value(self._current_ldac)

    def update_device_state(self, state: DeviceState) -> None:
        self._set_ble_enabled(state.connected)
        if not state.connected:
            self._decode_label.setText("Live Decoding Status (0x68): —")
            return
        if state.smart_light is not None:
            self._current_timer = state.smart_light.timer
            self._current_sens = state.smart_light.sensitivity
            self._timer_group.set_value(self._current_timer)
            self._sens_group.set_value(self._current_sens)
        if state.prompt_tone_enabled is not None:
            self._tone_toggle.setChecked(state.prompt_tone_enabled, animate=False)
        if state.ldac_mode is not None:
            self._current_ldac = state.ldac_mode
            self._ldac_group.set_value(state.ldac_mode)
        if state.audio_decoding is not None:
            self._decode_label.setText(
                f"Live Decoding Status (0x68): {state.audio_decoding.label} (0x{state.audio_decoding_raw:02X})"
            )
        elif state.audio_decoding_raw is not None:
            self._decode_label.setText(f"Live Decoding Status (0x68): 0x{state.audio_decoding_raw:02X}")
