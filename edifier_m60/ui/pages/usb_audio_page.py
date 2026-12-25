"""USB-C Audio (WASAPI) page: format inspector, balance, peak meter, and per-app session mixer."""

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

from ...usb_audio import (
    AudioSessionInfo,
    UsbAudioStatus,
    open_classic_sound_panel,
    open_windows_sound_settings,
    scalar_to_percent,
)
from ..widgets.cards import FluentCard
from ..widgets.level_meter import StereoLevelMeter


class UsbAudioPage(QWidget):
    volume_changed = Signal(float)
    mute_toggled = Signal()
    balance_changed = Signal(float)
    set_default_clicked = Signal()
    refresh_sessions_clicked = Signal()
    session_volume_changed = Signal(int, float)  # pid, scalar
    session_mute_toggled = Signal(int, bool)     # pid, new_muted

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._session_rows: dict[int, tuple[QSlider, QPushButton, QLabel]] = {}
        self._session_signature: tuple[tuple[int, str], ...] = ()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("USB-C Audio")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Windows Core Audio (WASAPI) endpoint control for EDIFIER M60 (VID_2D99 & PID_A094).")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Endpoint details card
        info_card = FluentCard("Endpoint Status & Format")
        self._default_btn = QPushButton("Set as Default Playback Device")
        self._default_btn.setObjectName("PrimaryButton")
        self._default_btn.clicked.connect(self.set_default_clicked.emit)
        info_card.add_header_widget(self._default_btn)

        info_grid = QGridLayout()
        info_grid.setSpacing(12)
        self._val_device = self._add_kv(info_grid, 0, 0, "Device")
        self._val_format = self._add_kv(info_grid, 0, 1, "Active Mix Format")
        self._val_role = self._add_kv(info_grid, 0, 2, "Windows Role")
        self._val_hires = self._add_kv(info_grid, 0, 3, "USB Audio Class")
        info_card.body.addLayout(info_grid)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        win_sound_btn = QPushButton("Open Windows Sound Settings")
        win_sound_btn.clicked.connect(open_windows_sound_settings)
        btn_row.addWidget(win_sound_btn)

        classic_btn = QPushButton("Classic Sound Panel (mmsys.cpl)")
        classic_btn.clicked.connect(open_classic_sound_panel)
        btn_row.addWidget(classic_btn)
        btn_row.addStretch(1)
        info_card.body.addLayout(btn_row)
        root.addWidget(info_card)

        # Master volume + stereo balance + peak meter
        mix_card = FluentCard("Master Output & Stereo Balance")
        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        vol_row.addWidget(QLabel("Master Volume"))
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.valueChanged.connect(self._on_vol_changed)
        vol_row.addWidget(self._vol_slider, 1)
        self._vol_pct_label = QLabel("-- %")
        self._vol_pct_label.setMinimumWidth(88)
        self._vol_pct_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        vol_row.addWidget(self._vol_pct_label)
        self._mute_btn = QPushButton("Mute")
        self._mute_btn.setMinimumWidth(72)
        self._mute_btn.clicked.connect(self.mute_toggled.emit)
        vol_row.addWidget(self._mute_btn)
        mix_card.body.addLayout(vol_row)

        bal_row = QHBoxLayout()
        bal_row.setSpacing(10)
        bal_row.addWidget(QLabel("L / R Balance"))
        lbl_l = QLabel("L")
        lbl_l.setStyleSheet("color: #9CA3AF; font-weight: 600;")
        bal_row.addWidget(lbl_l)
        self._bal_slider = QSlider(Qt.Orientation.Horizontal)
        self._bal_slider.setRange(-100, 100)
        self._bal_slider.setValue(0)
        self._bal_slider.valueChanged.connect(self._on_bal_changed)
        bal_row.addWidget(self._bal_slider, 1)
        lbl_r = QLabel("R")
        lbl_r.setStyleSheet("color: #9CA3AF; font-weight: 600;")
        bal_row.addWidget(lbl_r)
        self._bal_label = QLabel("Center")
        self._bal_label.setMinimumWidth(68)
        self._bal_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bal_row.addWidget(self._bal_label)
        reset_bal_btn = QPushButton("Center")
        reset_bal_btn.clicked.connect(self._reset_balance)
        bal_row.addWidget(reset_bal_btn)
        mix_card.body.addLayout(bal_row)

        self._meter = StereoLevelMeter()
        mix_card.body.addWidget(self._meter)
        root.addWidget(mix_card)

        # Per-app audio session mixer
        self._sessions_card = FluentCard(
            "Per-App Audio Mixer",
            "Applications currently routed to the Edifier M60 USB-C endpoint.",
        )
        refresh_btn = QPushButton("Refresh Apps")
        refresh_btn.clicked.connect(self.refresh_sessions_clicked.emit)
        self._sessions_card.add_header_widget(refresh_btn)

        self._sessions_container = QVBoxLayout()
        self._sessions_container.setSpacing(8)
        self._no_sessions_lbl = QLabel("No active app audio sessions detected on M60.")
        self._no_sessions_lbl.setObjectName("CardSubtitle")
        self._sessions_container.addWidget(self._no_sessions_lbl)
        self._sessions_card.body.addLayout(self._sessions_container)
        root.addWidget(self._sessions_card)

        root.addStretch(1)

    def _add_kv(self, grid: QGridLayout, row: int, col: int, label: str) -> QLabel:
        box = QVBoxLayout()
        box.setSpacing(2)
        k = QLabel(label)
        k.setObjectName("CardSubtitle")
        v = QLabel("—")
        v.setStyleSheet("font-size: 13px; font-weight: 600; color: #F3F4F6;")
        box.addWidget(k)
        box.addWidget(v)
        grid.addLayout(box, row, col)
        return v

    def _on_vol_changed(self, value: int) -> None:
        self._vol_pct_label.setText(f"{value} %")
        self.volume_changed.emit(value / 100.0)

    def _on_bal_changed(self, value: int) -> None:
        if value == 0:
            self._bal_label.setText("Center")
        elif value < 0:
            self._bal_label.setText(f"L {abs(value)}%")
        else:
            self._bal_label.setText(f"R {value}%")
        self.balance_changed.emit(value / 100.0)

    def _reset_balance(self) -> None:
        self._bal_slider.setValue(0)

    def _rebuild_session_rows(self, sessions: list[AudioSessionInfo]) -> None:
        while self._sessions_container.count():
            item = self._sessions_container.takeAt(0)
            w = item.widget()
            if w is not None and w is not self._no_sessions_lbl:
                w.deleteLater()
        self._session_rows.clear()

        if not sessions:
            self._no_sessions_lbl.setVisible(True)
            self._sessions_container.addWidget(self._no_sessions_lbl)
            return

        self._no_sessions_lbl.setVisible(False)
        for s in sessions:
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 2, 0, 2)
            row.setSpacing(10)

            dot = QLabel("●")
            dot.setStyleSheet(f"color: {'#10B981' if s.is_active else '#4B5563'}; font-size: 10px;")
            row.addWidget(dot)

            name_lbl = QLabel(s.display_name)
            name_lbl.setMinimumWidth(160)
            name_lbl.setStyleSheet("font-weight: 500;")
            row.addWidget(name_lbl)

            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(scalar_to_percent(s.volume_scalar))
            slider.valueChanged.connect(
                lambda val, pid=s.pid: self._on_session_slider(pid, val)
            )
            row.addWidget(slider, 1)

            pct_lbl = QLabel(f"{scalar_to_percent(s.volume_scalar)}%")
            pct_lbl.setMinimumWidth(42)
            pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(pct_lbl)

            mute_btn = QPushButton("Unmute" if s.muted else "Mute")
            mute_btn.setCheckable(True)
            mute_btn.setChecked(s.muted)
            mute_btn.setMinimumWidth(72)
            mute_btn.clicked.connect(
                lambda checked, pid=s.pid: self.session_mute_toggled.emit(pid, checked)
            )
            row.addWidget(mute_btn)

            self._sessions_container.addWidget(row_widget)
            self._session_rows[s.pid] = (slider, mute_btn, pct_lbl)

    def _on_session_slider(self, pid: int, value: int) -> None:
        if pid in self._session_rows:
            self._session_rows[pid][2].setText(f"{value}%")
        self.session_volume_changed.emit(pid, value / 100.0)

    def update_status(self, status: UsbAudioStatus, bit_perfect_locked: bool) -> None:
        if not status.connected:
            self._val_device.setText("Not connected")
            self._val_format.setText("—")
            self._val_role.setText("—")
            self._val_hires.setText("—")
            self._default_btn.setEnabled(False)
            self._vol_slider.setEnabled(False)
            self._mute_btn.setEnabled(False)
            self._bal_slider.setEnabled(False)
            self._meter.set_levels(0.0, 0.0)
            return

        self._val_device.setText(status.device_name)
        self._val_format.setText(status.format_label)
        self._val_role.setText("Default Output" if status.is_default else "Secondary Output")
        self._val_hires.setText("Hi-Res Capable (24/96)" if status.is_hires else "UAC 1.0 Stereo PCM")
        self._default_btn.setEnabled(not status.is_default)
        self._default_btn.setText(
            "Default Playback Device ✓" if status.is_default else "Set as Default Playback Device"
        )

        self._vol_slider.setEnabled(not bit_perfect_locked)
        self._mute_btn.setEnabled(True)
        self._bal_slider.setEnabled(True)

        pct = scalar_to_percent(status.volume_scalar)
        self._vol_slider.blockSignals(True)
        self._vol_slider.setValue(pct)
        self._vol_slider.blockSignals(False)
        self._vol_pct_label.setText("MUTED" if status.muted else f"{pct}% ({status.volume_db:+.1f} dB)")
        self._mute_btn.setText("Unmute" if status.muted else "Mute")

        bal_int = int(round(status.balance * 100))
        if not self._bal_slider.isSliderDown():
            self._bal_slider.blockSignals(True)
            self._bal_slider.setValue(bal_int)
            self._bal_slider.blockSignals(False)
            if bal_int == 0:
                self._bal_label.setText("Center")
            elif bal_int < 0:
                self._bal_label.setText(f"L {abs(bal_int)}%")
            else:
                self._bal_label.setText(f"R {bal_int}%")

        self._meter.set_levels(status.peak_left, status.peak_right)

    def update_sessions(self, sessions: list[AudioSessionInfo]) -> None:
        sig = tuple((s.pid, s.display_name) for s in sessions)
        if sig != self._session_signature:
            self._session_signature = sig
            self._rebuild_session_rows(sessions)
        else:
            for s in sessions:
                row = self._session_rows.get(s.pid)
                if row is None:
                    continue
                slider, mute_btn, pct_lbl = row
                if not slider.isSliderDown():
                    slider.blockSignals(True)
                    slider.setValue(scalar_to_percent(s.volume_scalar))
                    slider.blockSignals(False)
                    pct_lbl.setText(f"{scalar_to_percent(s.volume_scalar)}%")
                mute_btn.blockSignals(True)
                mute_btn.setChecked(s.muted)
                mute_btn.setText("Unmute" if s.muted else "Mute")
                mute_btn.blockSignals(False)

    def update_levels_only(self, left: float, right: float) -> None:
        self._meter.set_levels(left, right)
