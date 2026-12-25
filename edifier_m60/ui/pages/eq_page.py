"""Equalizer page with preset selector, interactive 6-band curve, sliders, and local preset library."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...config import SavedEqPreset
from ...protocol import (
    CUSTOM_EQ_BAND_COUNT,
    DEFAULT_EQ_BAND_FREQS,
    DeviceState,
    EqBand,
    EqPreset,
    format_freq_label,
    gain_code_to_db,
    gain_db_to_code,
)
from ..widgets.cards import FluentCard, SegmentedButtonGroup
from ..widgets.eq_canvas import EqCanvas


class EqPage(QWidget):
    preset_selected = Signal(object)       # EqPreset
    band_committed = Signal(object)        # EqBand
    all_bands_applied = Signal(list)       # list[EqBand]
    read_requested = Signal()
    meta_name_submitted = Signal(str)
    local_preset_saved = Signal(object)    # SavedEqPreset
    local_preset_deleted = Signal(str)

    def __init__(self, saved_presets: list[SavedEqPreset], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bands: list[EqBand] = [
            EqBand(index=i, freq_hz=DEFAULT_EQ_BAND_FREQS[i], gain_code=6, q_val=7)
            for i in range(CUSTOM_EQ_BAND_COUNT)
        ]
        self._saved_presets: list[SavedEqPreset] = list(saved_presets)
        self._ble_connected = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Equalizer")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Choose a factory DSP profile or sculpt the 6-band custom EQ (−3.0 to +3.0 dB in 0.5 dB steps)."
        )
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Preset row
        preset_card = FluentCard("Active DSP Profile")
        self._read_btn = QPushButton("Read from Speaker")
        self._read_btn.clicked.connect(self.read_requested.emit)
        preset_card.add_header_widget(self._read_btn)

        self._preset_group = SegmentedButtonGroup([(p.label, p) for p in EqPreset])
        self._preset_group.selection_changed.connect(lambda p: self.preset_selected.emit(p))
        preset_card.body.addWidget(self._preset_group)
        root.addWidget(preset_card)

        # Interactive 6-band editor card
        eq_card = FluentCard(
            "6-Band Custom EQ",
            "Drag handles on the curve or adjust the sliders below. Changes write live to the speaker.",
        )
        self._flat_btn = QPushButton("Flat (0 dB)")
        self._flat_btn.clicked.connect(self._reset_flat)
        eq_card.add_header_widget(self._flat_btn)

        self._apply_all_btn = QPushButton("Apply All Bands")
        self._apply_all_btn.setObjectName("PrimaryButton")
        self._apply_all_btn.clicked.connect(lambda: self.all_bands_applied.emit([b.clone() for b in self._bands]))
        eq_card.add_header_widget(self._apply_all_btn)

        self._canvas = EqCanvas()
        self._canvas.band_changed.connect(self._on_canvas_drag)
        self._canvas.band_committed.connect(self._on_canvas_commit)
        eq_card.body.addWidget(self._canvas)

        sliders_grid = QGridLayout()
        sliders_grid.setSpacing(10)
        self._sliders: list[QSlider] = []
        self._db_labels: list[QLabel] = []
        self._freq_labels: list[QLabel] = []

        for i in range(CUSTOM_EQ_BAND_COUNT):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            db_lbl = QLabel("0.0 dB")
            db_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            db_lbl.setStyleSheet("font-weight: 600; font-size: 12px; color: #60A5FA;")
            col.addWidget(db_lbl)

            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(0, 12)  # code 0..12 => -3.0..+3.0 dB
            slider.setValue(6)
            slider.setMinimumHeight(110)
            slider.valueChanged.connect(lambda val, idx=i: self._on_slider_changed(idx, val))
            slider.sliderReleased.connect(lambda idx=i: self._on_slider_released(idx))
            col.addWidget(slider, 0, Qt.AlignmentFlag.AlignHCenter)

            freq_lbl = QLabel(format_freq_label(DEFAULT_EQ_BAND_FREQS[i]))
            freq_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            freq_lbl.setStyleSheet("font-size: 11px; color: #9CA3AF;")
            col.addWidget(freq_lbl)

            sliders_grid.addLayout(col, 0, i)
            self._sliders.append(slider)
            self._db_labels.append(db_lbl)
            self._freq_labels.append(freq_lbl)

        eq_card.body.addLayout(sliders_grid)
        root.addWidget(eq_card)

        # Collapsible advanced params + preset library side-by-side
        bottom_grid = QGridLayout()
        bottom_grid.setSpacing(14)

        # Local Preset Library + speaker label
        lib_card = FluentCard("Saved Custom Presets", "Store unlimited local presets & label speaker memory (0x47)")
        combo_row = QHBoxLayout()
        self._preset_combo = QComboBox()
        combo_row.addWidget(self._preset_combo, 1)

        self._load_btn = QPushButton("Load & Apply")
        self._load_btn.clicked.connect(self._load_selected_preset)
        combo_row.addWidget(self._load_btn)

        self._del_btn = QPushButton("Delete")
        self._del_btn.clicked.connect(self._delete_selected_preset)
        combo_row.addWidget(self._del_btn)
        lib_card.body.addLayout(combo_row)

        save_row = QHBoxLayout()
        self._preset_name_edit = QLineEdit()
        self._preset_name_edit.setPlaceholderText("New preset name (e.g., Desk Nearfield)")
        save_row.addWidget(self._preset_name_edit, 1)

        save_btn = QPushButton("Save Locally")
        save_btn.clicked.connect(self._save_local_preset)
        save_row.addWidget(save_btn)

        self._meta_btn = QPushButton("Write Label to M60")
        self._meta_btn.clicked.connect(self._submit_meta_name)
        save_row.addWidget(self._meta_btn)
        lib_card.body.addLayout(save_row)

        self._speaker_meta_label = QLabel("Speaker EQ metadata: —")
        self._speaker_meta_label.setObjectName("CardSubtitle")
        lib_card.body.addWidget(self._speaker_meta_label)
        bottom_grid.addWidget(lib_card, 0, 0)

        # Advanced freq / Q card
        adv_card = FluentCard(
            "Advanced Band Parameters",
            "Per-band center Hz & Q. Note: M60 firmware 2.4.1 stores frequency but resets Q read-back to 7.",
        )
        self._toggle_adv_btn = QPushButton("Show Advanced Controls")
        self._toggle_adv_btn.setCheckable(True)
        self._toggle_adv_btn.toggled.connect(self._on_toggle_adv)
        adv_card.add_header_widget(self._toggle_adv_btn)

        self._adv_container = QWidget()
        adv_grid = QGridLayout(self._adv_container)
        adv_grid.setContentsMargins(0, 4, 0, 0)
        adv_grid.setSpacing(6)
        adv_grid.addWidget(QLabel("Band"), 0, 0)
        adv_grid.addWidget(QLabel("Freq (Hz)"), 0, 1)
        adv_grid.addWidget(QLabel("Q"), 0, 2)

        self._freq_spins: list[QSpinBox] = []
        self._q_spins: list[QSpinBox] = []
        for i in range(CUSTOM_EQ_BAND_COUNT):
            adv_grid.addWidget(QLabel(f"#{i + 1}"), i + 1, 0)
            fs = QSpinBox()
            fs.setRange(20, 20000)
            fs.setValue(DEFAULT_EQ_BAND_FREQS[i])
            fs.valueChanged.connect(lambda val, idx=i: self._on_freq_changed(idx, val))
            adv_grid.addWidget(fs, i + 1, 1)
            self._freq_spins.append(fs)

            qs = QSpinBox()
            qs.setRange(1, 50)
            qs.setValue(7)
            qs.valueChanged.connect(lambda val, idx=i: self._on_q_changed(idx, val))
            adv_grid.addWidget(qs, i + 1, 2)
            self._q_spins.append(qs)

        self._adv_container.setVisible(False)
        adv_card.body.addWidget(self._adv_container)
        bottom_grid.addWidget(adv_card, 0, 1)

        root.addLayout(bottom_grid)
        root.addStretch(1)

        self.set_saved_presets(saved_presets)
        self._set_ble_enabled(False)

    def _on_toggle_adv(self, checked: bool) -> None:
        self._adv_container.setVisible(checked)
        self._toggle_adv_btn.setText("Hide Advanced Controls" if checked else "Show Advanced Controls")

    def _set_ble_enabled(self, enabled: bool) -> None:
        self._ble_connected = enabled
        self._preset_group.setEnabled(enabled)
        self._read_btn.setEnabled(enabled)
        self._apply_all_btn.setEnabled(enabled)
        self._meta_btn.setEnabled(enabled)
        self._canvas.setEnabled(enabled)
        for s in self._sliders:
            s.setEnabled(enabled)
        self._flat_btn.setEnabled(enabled)

    def _sync_widgets_from_bands(self) -> None:
        freqs = [b.freq_hz for b in self._bands]
        gains = [b.gain_db for b in self._bands]
        self._canvas.set_bands(freqs, gains)
        for i, b in enumerate(self._bands):
            self._sliders[i].blockSignals(True)
            self._sliders[i].setValue(b.gain_code)
            self._sliders[i].blockSignals(False)
            self._db_labels[i].setText(f"{b.gain_db:+.1f} dB")
            self._freq_labels[i].setText(format_freq_label(b.freq_hz))
            self._freq_spins[i].blockSignals(True)
            self._freq_spins[i].setValue(b.freq_hz)
            self._freq_spins[i].blockSignals(False)
            self._q_spins[i].blockSignals(True)
            self._q_spins[i].setValue(b.q_val)
            self._q_spins[i].blockSignals(False)

    def _on_canvas_drag(self, idx: int, gain_db: float) -> None:
        code = gain_db_to_code(gain_db)
        self._bands[idx].gain_code = code
        self._sliders[idx].blockSignals(True)
        self._sliders[idx].setValue(code)
        self._sliders[idx].blockSignals(False)
        self._db_labels[idx].setText(f"{gain_code_to_db(code):+.1f} dB")

    def _on_canvas_commit(self, idx: int, gain_db: float) -> None:
        self._bands[idx].gain_code = gain_db_to_code(gain_db)
        if self._ble_connected:
            self.band_committed.emit(self._bands[idx].clone())

    def _on_slider_changed(self, idx: int, code: int) -> None:
        self._bands[idx].gain_code = code
        db = gain_code_to_db(code)
        self._db_labels[idx].setText(f"{db:+.1f} dB")
        self._canvas.set_band_gain(idx, db)

    def _on_slider_released(self, idx: int) -> None:
        if self._ble_connected:
            self.band_committed.emit(self._bands[idx].clone())

    def _on_freq_changed(self, idx: int, val: int) -> None:
        self._bands[idx].freq_hz = val
        self._freq_labels[idx].setText(format_freq_label(val))
        self._canvas.set_bands([b.freq_hz for b in self._bands], [b.gain_db for b in self._bands])

    def _on_q_changed(self, idx: int, val: int) -> None:
        self._bands[idx].q_val = val

    def _reset_flat(self) -> None:
        for b in self._bands:
            b.gain_code = 6
        self._sync_widgets_from_bands()
        if self._ble_connected:
            self.all_bands_applied.emit([b.clone() for b in self._bands])

    def set_saved_presets(self, presets: list[SavedEqPreset]) -> None:
        self._saved_presets = list(presets)
        current = self._preset_combo.currentText()
        self._preset_combo.clear()
        for p in self._saved_presets:
            self._preset_combo.addItem(p.name)
        idx = self._preset_combo.findText(current)
        if idx >= 0:
            self._preset_combo.setCurrentIndex(idx)

    def _load_selected_preset(self) -> None:
        name = self._preset_combo.currentText()
        for p in self._saved_presets:
            if p.name == name:
                self._bands = p.to_eq_bands()
                self._sync_widgets_from_bands()
                if self._ble_connected:
                    self.all_bands_applied.emit([b.clone() for b in self._bands])
                break

    def _save_local_preset(self) -> None:
        name = self._preset_name_edit.text().strip()
        if not name:
            return
        preset = SavedEqPreset.from_bands(name, self._bands)
        self.local_preset_saved.emit(preset)
        self._preset_name_edit.clear()

    def _delete_selected_preset(self) -> None:
        name = self._preset_combo.currentText()
        if name:
            self.local_preset_deleted.emit(name)

    def _submit_meta_name(self) -> None:
        name = self._preset_name_edit.text().strip() or self._preset_combo.currentText().strip()
        if name:
            self.meta_name_submitted.emit(name)

    def update_device_state(self, state: DeviceState) -> None:
        self._set_ble_enabled(state.connected)
        if not state.connected:
            return
        if state.eq_preset is not None:
            self._preset_group.set_value(state.eq_preset)
        if state.custom_eq.bands and len(state.custom_eq.bands) == CUSTOM_EQ_BAND_COUNT:
            self._bands = [b.clone() for b in state.custom_eq.bands]
            self._sync_widgets_from_bands()
        meta_parts: list[str] = []
        if state.custom_eq.name:
            meta_parts.append(f"Name: '{state.custom_eq.name}'")
        if state.custom_eq.timestamp:
            meta_parts.append(f"Timestamp: {state.custom_eq.timestamp}")
        self._speaker_meta_label.setText(
            "Speaker EQ metadata: " + (" • ".join(meta_parts) if meta_parts else "None stored")
        )
