"""Device & BLE page: scanner, identity/rename, D8 capabilities, and guarded admin commands."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...ble_client import ScannedDevice
from ...protocol import MAX_DEVICE_NAME_BYTES, DeviceState, format_hex
from ..widgets.cards import FluentCard


class DevicePage(QWidget):
    scan_requested = Signal()
    connect_requested = Signal(str, str)  # address, name
    disconnect_requested = Signal()
    refresh_all_requested = Signal()
    rename_requested = Signal(str)
    a2dp_disconnect_requested = Signal()
    pairing_mode_requested = Signal()
    power_off_requested = Signal()
    factory_reset_requested = Signal()

    def __init__(self, last_address: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._devices: list[ScannedDevice] = []
        self._ble_connected = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Device & BLE")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Bluetooth Low Energy discovery, device identity, D8 capabilities, and admin controls.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # 1. BLE Connection Manager
        conn_card = FluentCard(
            "BLE Connection Manager",
            "Tip: Close the phone EDIFIER ConneX app (M60 allows only 1 BLE connection). "
            "If the M60 isn't advertising while idle, tap the top panel or play audio briefly.",
        )
        self._scan_btn = QPushButton("Scan for M60")
        self._scan_btn.setObjectName("PrimaryButton")
        self._scan_btn.clicked.connect(self.scan_requested.emit)
        conn_card.add_header_widget(self._scan_btn)

        self._disconnect_btn = QPushButton("Disconnect")
        self._disconnect_btn.clicked.connect(self.disconnect_requested.emit)
        conn_card.add_header_widget(self._disconnect_btn)

        self._show_all_cb = QCheckBox("Show unnamed / non-Edifier BLE devices")
        self._show_all_cb.toggled.connect(lambda _c: self._populate_device_list())
        conn_card.body.addWidget(self._show_all_cb)

        self._device_list = QListWidget()
        self._device_list.setMinimumHeight(130)
        self._device_list.itemDoubleClicked.connect(lambda _i: self._connect_selected())
        conn_card.body.addWidget(self._device_list)

        manual_row = QHBoxLayout()
        manual_row.setSpacing(8)
        self._addr_edit = QLineEdit(last_address)
        self._addr_edit.setPlaceholderText("Manual BLE MAC address (e.g., AA:BB:CC:DD:EE:FF)")
        manual_row.addWidget(self._addr_edit, 1)

        self._connect_btn = QPushButton("Connect Selected / Address")
        self._connect_btn.setObjectName("PrimaryButton")
        self._connect_btn.clicked.connect(self._connect_selected)
        manual_row.addWidget(self._connect_btn)
        conn_card.body.addLayout(manual_row)
        root.addWidget(conn_card)

        # 2. Identity & Telemetry
        id_card = FluentCard("Device Identity & Telemetry")
        self._refresh_btn = QPushButton("Refresh All State")
        self._refresh_btn.clicked.connect(self.refresh_all_requested.emit)
        id_card.add_header_widget(self._refresh_btn)

        id_grid = QGridLayout()
        id_grid.setSpacing(12)
        self._val_name = self._add_kv(id_grid, 0, 0, "Speaker Name (0xC9)")
        self._val_fw = self._add_kv(id_grid, 0, 1, "Firmware (0xC6)")
        self._val_mac = self._add_kv(id_grid, 0, 2, "Classic BT MAC (0xC8)")
        self._val_a2dp = self._add_kv(id_grid, 0, 3, "A2DP State (0xC3)")
        id_card.body.addLayout(id_grid)

        rename_row = QHBoxLayout()
        rename_row.setSpacing(8)
        self._rename_edit = QLineEdit()
        self._rename_edit.setPlaceholderText("New Bluetooth / ConneX speaker name")
        self._rename_edit.textChanged.connect(self._update_byte_counter)
        rename_row.addWidget(self._rename_edit, 1)

        self._byte_counter = QLabel(f"0 / {MAX_DEVICE_NAME_BYTES} bytes")
        self._byte_counter.setObjectName("CardSubtitle")
        rename_row.addWidget(self._byte_counter)

        self._rename_btn = QPushButton("Rename Speaker")
        self._rename_btn.clicked.connect(self._on_rename)
        rename_row.addWidget(self._rename_btn)
        id_card.body.addLayout(rename_row)
        root.addWidget(id_card)

        # 3. Capabilities grid (0xD8)
        cap_card = FluentCard("Hardware Capabilities (0xD8)")
        self._cap_raw_lbl = QLabel("Raw: —")
        self._cap_raw_lbl.setObjectName("CardSubtitle")
        self._cap_raw_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; color: #9CA3AF;")
        cap_card.add_header_widget(self._cap_raw_lbl)

        self._cap_grid = QGridLayout()
        self._cap_grid.setSpacing(6)
        self._cap_placeholder = QLabel("Connect over BLE to inspect D8 capability flags.")
        self._cap_placeholder.setObjectName("CardSubtitle")
        self._cap_grid.addWidget(self._cap_placeholder, 0, 0)
        cap_card.body.addLayout(self._cap_grid)
        root.addWidget(cap_card)

        # 4. Power & Admin Actions
        admin_card = FluentCard(
            "Power & Maintenance Commands",
            "Guarded with confirmation prompts to prevent accidental disconnects or resets.",
        )
        adm_row = QHBoxLayout()
        adm_row.setSpacing(10)

        self._a2dp_btn = QPushButton("Disconnect A2DP (0xCD)")
        self._a2dp_btn.setObjectName("WarningButton")
        self._a2dp_btn.clicked.connect(self._confirm_a2dp_disconnect)
        adm_row.addWidget(self._a2dp_btn)

        self._pair_btn = QPushButton("BT Pairing Mode (0xCF)")
        self._pair_btn.setObjectName("WarningButton")
        self._pair_btn.clicked.connect(self._confirm_pairing_mode)
        adm_row.addWidget(self._pair_btn)

        self._power_btn = QPushButton("Power Off Speaker (0xCE)")
        self._power_btn.setObjectName("DangerButton")
        self._power_btn.clicked.connect(self._confirm_power_off)
        adm_row.addWidget(self._power_btn)

        self._reset_btn = QPushButton("Factory Reset (0x07)")
        self._reset_btn.setObjectName("DangerButton")
        self._reset_btn.clicked.connect(self._confirm_factory_reset)
        adm_row.addWidget(self._reset_btn)

        admin_card.body.addLayout(adm_row)
        root.addWidget(admin_card)
        root.addStretch(1)

        self._set_ble_enabled(False)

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

    def _set_ble_enabled(self, enabled: bool) -> None:
        self._ble_connected = enabled
        self._disconnect_btn.setEnabled(enabled)
        self._refresh_btn.setEnabled(enabled)
        self._rename_edit.setEnabled(enabled)
        self._rename_btn.setEnabled(enabled)
        self._a2dp_btn.setEnabled(enabled)
        self._pair_btn.setEnabled(enabled)
        self._power_btn.setEnabled(enabled)
        self._reset_btn.setEnabled(enabled)

    def set_scanning(self, scanning: bool) -> None:
        self._scan_btn.setEnabled(not scanning)
        self._scan_btn.setText("Scanning…" if scanning else "Scan for M60")

    def set_scanned_devices(self, devices: list[ScannedDevice]) -> None:
        self._devices = list(devices)
        self._populate_device_list()

    def _populate_device_list(self) -> None:
        self._device_list.clear()
        show_all = self._show_all_cb.isChecked()
        shown = 0
        first_m60_row: int | None = None
        for d in self._devices:
            if not show_all and not d.is_edifier_match:
                continue
            if d.is_m60_exact:
                badge = "★ EDIFIER M60"
                if first_m60_row is None:
                    first_m60_row = shown
            elif d.is_edifier_match:
                badge = "Edifier (other)"
            else:
                badge = "BLE"
            rssi_txt = f"{d.rssi} dBm" if d.rssi > -900 else "—"
            item = QListWidgetItem(f"[{badge}]  {d.name}   •   {d.address}   •   {rssi_txt}")
            item.setData(Qt.ItemDataRole.UserRole, (d.address, d.name))
            self._device_list.addItem(item)
            shown += 1

        if first_m60_row is not None:
            self._device_list.setCurrentRow(first_m60_row)

        if shown == 0:
            placeholder = QListWidgetItem(
                "No Edifier candidates found yet. Try 'Show unnamed / non-Edifier BLE devices' "
                "or tap the speaker to wake BLE."
            )
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self._device_list.addItem(placeholder)

    def _connect_selected(self) -> None:
        item = self._device_list.currentItem()
        if item is not None:
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, tuple) and len(data) == 2:
                addr, name = data
                self._addr_edit.setText(addr)
                self.connect_requested.emit(addr, name)
                return
        manual = self._addr_edit.text().strip()
        if manual:
            self.connect_requested.emit(manual, "")

    def _update_byte_counter(self, text: str) -> None:
        n = len(text.encode("utf-8"))
        self._byte_counter.setText(f"{n} / {MAX_DEVICE_NAME_BYTES} bytes")
        over = n > MAX_DEVICE_NAME_BYTES
        self._byte_counter.setStyleSheet(
            f"font-size: 11px; color: {'#EF4444' if over else '#9CA3AF'};"
        )
        self._rename_btn.setEnabled(self._ble_connected and 0 < n <= MAX_DEVICE_NAME_BYTES)

    def _on_rename(self) -> None:
        name = self._rename_edit.text().strip()
        if name and len(name.encode("utf-8")) <= MAX_DEVICE_NAME_BYTES:
            self.rename_requested.emit(name)

    def _confirm_a2dp_disconnect(self) -> None:
        res = QMessageBox.question(
            self,
            "Disconnect A2DP?",
            "Send 0xCD to disconnect Bluetooth audio?\n\n"
            "On Edifier M60, this may drop both the Classic BT and BLE links.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.a2dp_disconnect_requested.emit()

    def _confirm_pairing_mode(self) -> None:
        res = QMessageBox.question(
            self,
            "Enter Pairing Mode?",
            "Send 0xCF to put the Edifier M60 into Bluetooth pairing mode?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.pairing_mode_requested.emit()

    def _confirm_power_off(self) -> None:
        res = QMessageBox.warning(
            self,
            "Power Off Speaker?",
            "Send 0xCE to power off your Edifier M60 monitors?\n\n"
            "You will need to press the speaker's physical button to turn them back on.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.power_off_requested.emit()

    def _confirm_factory_reset(self) -> None:
        res1 = QMessageBox.warning(
            self,
            "Factory Reset Edifier M60?",
            "This sends 0x07 to erase custom EQ, Bluetooth pairings, and speaker settings.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res1 != QMessageBox.StandardButton.Yes:
            return
        res2 = QMessageBox.critical(
            self,
            "Final Confirmation",
            "Are you completely sure you want to factory-reset the Edifier M60?",
            QMessageBox.StandardButton.Reset | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res2 == QMessageBox.StandardButton.Reset:
            self.factory_reset_requested.emit()

    def update_device_state(self, state: DeviceState) -> None:
        self._set_ble_enabled(state.connected)
        if state.ble_address and not self._addr_edit.text().strip():
            self._addr_edit.setText(state.ble_address)

        if not state.connected:
            self._val_name.setText("—")
            self._val_fw.setText("—")
            self._val_mac.setText("—")
            self._val_a2dp.setText("—")
            return

        self._val_name.setText(state.device_name or "EDIFIER M60")
        if state.device_name and not self._rename_edit.hasFocus():
            self._rename_edit.blockSignals(True)
            self._rename_edit.setText(state.device_name)
            self._rename_edit.blockSignals(False)
            self._update_byte_counter(state.device_name)
        self._val_fw.setText(f"v{state.firmware_version}" if state.firmware_version else "—")
        self._val_mac.setText(state.classic_bt_addr or "—")
        if state.a2dp_state is not None:
            self._val_a2dp.setText(state.a2dp_state.label)
        elif state.a2dp_state_raw is not None:
            self._val_a2dp.setText(f"0x{state.a2dp_state_raw:02X}")
        else:
            self._val_a2dp.setText("—")

        # Update D8 capability grid
        if state.capabilities is not None:
            self._cap_raw_lbl.setText(f"Raw: {format_hex(state.capabilities.raw)}")
            while self._cap_grid.count():
                item = self._cap_grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
            rows = state.capabilities.as_flag_rows()
            for idx, (label, supported, note) in enumerate(rows):
                r = idx // 2
                c = (idx % 2) * 2
                dot = "✓" if supported else "—"
                color = "#10B981" if supported else "#6B7280"
                name_lbl = QLabel(f"{dot}  {label}")
                name_lbl.setStyleSheet(f"color: {color}; font-weight: 600; font-size: 12px;")
                note_lbl = QLabel(note)
                note_lbl.setStyleSheet("color: #9CA3AF; font-size: 11px;")
                self._cap_grid.addWidget(name_lbl, r, c)
                self._cap_grid.addWidget(note_lbl, r, c + 1)
