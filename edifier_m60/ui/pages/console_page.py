"""Protocol Console page: live TX/RX hex frame inspector and raw command sender."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...protocol import build_frame, format_hex
from ..widgets.cards import FluentCard

MAX_LOG_ROWS = 400


class ConsolePage(QWidget):
    raw_command_sent = Signal(int, bytes)  # opcode, payload

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ble_connected = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Protocol Console")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Live Edifier M60 BLE frame inspector (AA EC / BB EC / CC EC) and raw opcode tester.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Log table card
        log_card = FluentCard("Frame Traffic Log")
        copy_btn = QPushButton("Copy Log")
        copy_btn.clicked.connect(self._copy_log)
        log_card.add_header_widget(copy_btn)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_log)
        log_card.add_header_widget(clear_btn)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Time", "Dir", "Summary", "Raw Frame (Hex)"])
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._table.setMinimumHeight(310)
        log_card.body.addWidget(self._table)
        root.addWidget(log_card, 1)

        # Raw command sender
        raw_card = FluentCard(
            "Raw Frame Sender",
            "Automatically wraps payload in AA EC <opcode> <len_hi> <len_lo> <payload> <checksum>.",
        )
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel("Opcode (hex):"))
        self._opcode_edit = QLineEdit("66")
        self._opcode_edit.setFixedWidth(74)
        self._opcode_edit.textChanged.connect(self._update_preview)
        row.addWidget(self._opcode_edit)

        row.addWidget(QLabel("Payload (hex):"))
        self._payload_edit = QLineEdit("")
        self._payload_edit.setPlaceholderText("Optional, e.g., 0F 02")
        self._payload_edit.textChanged.connect(self._update_preview)
        row.addWidget(self._payload_edit, 1)

        self._send_btn = QPushButton("Send Frame")
        self._send_btn.setObjectName("PrimaryButton")
        self._send_btn.clicked.connect(self._on_send)
        row.addWidget(self._send_btn)
        raw_card.body.addLayout(row)

        self._preview_label = QLabel("Frame preview: AA EC 66 00 00 FC")
        self._preview_label.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #60A5FA;")
        raw_card.body.addWidget(self._preview_label)
        root.addWidget(raw_card)

        self.set_connected(False)
        self._update_preview()

    def set_connected(self, connected: bool) -> None:
        self._ble_connected = connected
        self._send_btn.setEnabled(connected)

    def append_frame(self, direction: str, raw: bytes, summary: str) -> None:
        if self._table.rowCount() >= MAX_LOG_ROWS:
            self._table.removeRow(0)
        row = self._table.rowCount()
        self._table.insertRow(row)

        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        ts_item = QTableWidgetItem(ts)
        dir_item = QTableWidgetItem(direction)
        dir_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        dir_item.setForeground(QColor("#60A5FA" if direction == "TX" else "#10B981"))
        sum_item = QTableWidgetItem(summary)
        hex_item = QTableWidgetItem(format_hex(raw))
        hex_item.setForeground(QColor("#D1D5DB"))

        self._table.setItem(row, 0, ts_item)
        self._table.setItem(row, 1, dir_item)
        self._table.setItem(row, 2, sum_item)
        self._table.setItem(row, 3, hex_item)
        self._table.scrollToBottom()

    def _parse_inputs(self) -> tuple[int, bytes] | None:
        op_str = self._opcode_edit.text().strip().lower().replace("0x", "")
        if not op_str:
            return None
        opcode = int(op_str, 16)
        if not (0 <= opcode <= 0xFF):
            return None
        payload_str = (
            self._payload_edit.text()
            .strip()
            .replace("0x", "")
            .replace(",", " ")
            .replace(" ", "")
        )
        if len(payload_str) % 2 != 0:
            return None
        payload = bytes.fromhex(payload_str) if payload_str else b""
        return opcode, payload

    def _update_preview(self) -> None:
        try:
            parsed = self._parse_inputs()
            if parsed is None:
                self._preview_label.setText("Frame preview: invalid hex input")
                self._preview_label.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #EF4444;")
                return
            opcode, payload = parsed
            frame = build_frame(opcode, payload)
            self._preview_label.setText(f"Frame preview: {format_hex(frame)}")
            self._preview_label.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #60A5FA;")
        except Exception:
            self._preview_label.setText("Frame preview: invalid hex input")
            self._preview_label.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #EF4444;")

    def _on_send(self) -> None:
        if not self._ble_connected:
            return
        try:
            parsed = self._parse_inputs()
            if parsed is None:
                return
            self.raw_command_sent.emit(parsed[0], parsed[1])
        except Exception:
            pass

    def _clear_log(self) -> None:
        self._table.setRowCount(0)

    def _copy_log(self) -> None:
        lines = []
        for r in range(self._table.rowCount()):
            cols = [self._table.item(r, c).text() for c in range(4)]
            lines.append("\t".join(cols))
        QGuiApplication.clipboard().setText("\n".join(lines))
