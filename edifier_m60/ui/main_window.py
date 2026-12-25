"""Main Windows 11 Fluent Dark window integrating USB-C WASAPI, BLE GATT, tray, and hotkeys."""

from __future__ import annotations

from typing import Coroutine

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import __app_name__, __version__
from ..autostart import is_autostart_enabled, set_autostart_enabled
from ..ble_client import EdifierBleClient, ScannedDevice
from ..config import ConfigStore, SavedEqPreset
from ..hotkeys import GlobalHotkeyManager
from ..protocol import (
    DeviceState,
    EqBand,
    EqPreset,
    InputSource,
    LdacMode,
    M60_MAX_VOLUME,
    MediaAction,
    SmartLightSensitivity,
    SmartLightTimer,
)
from ..usb_audio import UsbAudioController, UsbAudioStatus, send_windows_media_key
from .pages.console_page import ConsolePage
from .pages.dashboard_page import DashboardPage
from .pages.device_page import DevicePage
from .pages.eq_page import EqPage
from .pages.hardware_page import HardwarePage
from .pages.usb_audio_page import UsbAudioPage
from .speaker_widget import SpeakerWidgetWindow
from .theme import (
    ACCENT_AMBER,
    ACCENT_BLUE,
    ACCENT_GREEN,
    ACCENT_RED,
    FLUENT_DARK_QSS,
    create_app_icon,
)
from .widgets.cards import StatusPill


class MainWindow(QMainWindow):
    def __init__(
        self,
        *,
        app: QApplication | None = None,
        config_store: ConfigStore | None = None,
        usb_controller: UsbAudioController | None = None,
        ble_client: EdifierBleClient | None = None,
        enable_tray: bool = True,
        enable_hotkeys: bool = True,
        enable_autoconnect: bool = True,
    ) -> None:
        super().__init__()
        self._app = app or QApplication.instance()
        self.config_store = config_store or ConfigStore()
        self.usb = usb_controller or UsbAudioController()
        self.ble = ble_client or EdifierBleClient(self)
        self._hotkeys = GlobalHotkeyManager(self)
        self._force_quit = False
        self._shut_down = False
        self._last_usb_status = UsbAudioStatus()
        self._enable_tray = enable_tray and QSystemTrayIcon.isSystemTrayAvailable()
        self._enable_hotkeys = enable_hotkeys

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(1140, 760)
        self.setMinimumSize(940, 640)
        self.setWindowIcon(create_app_icon(ACCENT_BLUE))
        self.setStyleSheet(FLUENT_DARK_QSS)

        self._build_ui()
        self.speaker_widget = SpeakerWidgetWindow(
            always_on_top=self.config_store.config.widget_always_on_top
        )
        self._restore_widget_position()
        self._wire_signals()
        self._setup_tray()
        self._setup_timers()

        # Apply saved desktop & BLE reliability preferences
        self.ble.keepalive_enabled = self.config_store.config.ble_keepalive_enabled
        self.ble.keepalive_interval_sec = self.config_store.config.ble_keepalive_interval_sec
        self.ble.auto_reconnect_enabled = self.config_store.config.ble_auto_reconnect
        self.dashboard_page.set_bit_perfect_checked(self.config_store.config.bit_perfect_lock)
        if self._enable_hotkeys and self.config_store.config.global_hotkeys_enabled and self._app is not None:
            failed = self._hotkeys.register_all(self._app)
            if failed:
                self._set_status(f"Some global hotkeys could not register (in use): {', '.join(failed)}")

        # Initial USB-C probe
        self._poll_usb_status()

        # Optional auto-connect BLE after loop starts
        if enable_autoconnect and self.config_store.config.auto_connect_ble and self.config_store.config.last_ble_address:
            QTimer.singleShot(800, self._attempt_autoconnect)

    # ------------------------------------------------------------------
    # UI layout
    # ------------------------------------------------------------------
    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _build_ui(self) -> None:
        root_widget = QWidget()
        root_widget.setObjectName("RootContainer")
        self.setCentralWidget(root_widget)

        outer = QHBoxLayout(root_widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Left sidebar rail
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 14)
        sb_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_icon = QLabel()
        brand_icon.setPixmap(create_app_icon(ACCENT_BLUE, 34).pixmap(34, 34))
        brand_row.addWidget(brand_icon)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        bt_title = QLabel("EDIFIER M60")
        bt_title.setObjectName("AppBrandTitle")
        bt_sub = QLabel("Desktop Monitor Control")
        bt_sub.setObjectName("AppBrandSubtitle")
        brand_text.addWidget(bt_title)
        brand_text.addWidget(bt_sub)
        brand_row.addLayout(brand_text, 1)
        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(18)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        nav_items = [
            ("◈   Overview", 0),
            ("≋   Equalizer", 1),
            ("◉   USB-C Audio", 2),
            ("⚙   Hardware & Settings", 3),
            ("⟡   Device & BLE", 4),
            (">_  Protocol Console", 5),
        ]
        self._nav_buttons: list[QPushButton] = []
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._nav_group.addButton(btn, idx)
            sb_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        self._nav_buttons[0].setChecked(True)
        sb_layout.addStretch(1)

        footer_lbl = QLabel(f"v{__version__}  •  USB-C + BLE")
        footer_lbl.setObjectName("AppBrandSubtitle")
        footer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(footer_lbl)
        outer.addWidget(sidebar)

        # Right area: top header + stacked pages + bottom status strip
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        header = QFrame()
        header.setObjectName("TopHeader")
        header.setFixedHeight(54)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(20, 0, 20, 0)
        h_layout.setSpacing(10)

        self._usb_pill = StatusPill("USB-C: Checking…", "#6B7280")
        h_layout.addWidget(self._usb_pill)

        self._ble_pill = StatusPill("BLE: Disconnected", "#6B7280")
        h_layout.addWidget(self._ble_pill)

        h_layout.addStretch(1)

        self._header_summary = QLabel("USB-C & BLE ready")
        self._header_summary.setObjectName("CardSubtitle")
        h_layout.addWidget(self._header_summary)

        self._widget_mode_btn = QPushButton("Speaker Widget")
        self._widget_mode_btn.setToolTip("Switch to compact speaker-shaped floating widget")
        self._widget_mode_btn.clicked.connect(self.show_speaker_widget)
        h_layout.addWidget(self._widget_mode_btn)

        self._header_action_btn = QPushButton("Connect BLE")
        self._header_action_btn.setObjectName("PrimaryButton")
        self._header_action_btn.clicked.connect(self._on_header_action_clicked)
        h_layout.addWidget(self._header_action_btn)

        right_col.addWidget(header)

        # Pages
        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage()
        self.eq_page = EqPage(self.config_store.config.saved_eq_presets)
        self.usb_page = UsbAudioPage()
        self.hardware_page = HardwarePage(self.config_store.config, is_autostart_enabled())
        self.device_page = DevicePage(self.config_store.config.last_ble_address)
        self.console_page = ConsolePage()

        self.stack.addWidget(self._wrap_scroll(self.dashboard_page))
        self.stack.addWidget(self._wrap_scroll(self.eq_page))
        self.stack.addWidget(self._wrap_scroll(self.usb_page))
        self.stack.addWidget(self._wrap_scroll(self.hardware_page))
        self.stack.addWidget(self._wrap_scroll(self.device_page))
        self.stack.addWidget(self._wrap_scroll(self.console_page))
        right_col.addWidget(self.stack, 1)

        # Status bar strip
        status_frame = QFrame()
        status_frame.setStyleSheet(
            "QFrame { background-color: #14171D; border-top: 1px solid #282D38; }"
        )
        status_frame.setFixedHeight(28)
        st_layout = QHBoxLayout(status_frame)
        st_layout.setContentsMargins(18, 0, 18, 0)
        self._status_label = QLabel("Ready — USB-C audio active, connect BLE for hardware speaker controls.")
        self._status_label.setObjectName("StatusBarLabel")
        st_layout.addWidget(self._status_label, 1)
        right_col.addWidget(status_frame)

        outer.addLayout(right_col, 1)

    def _wire_signals(self) -> None:
        self._nav_group.idClicked.connect(self.stack.setCurrentIndex)

        # Dashboard signals
        self.dashboard_page.input_selected.connect(
            lambda src: self._spawn(self.ble.set_input(src))
        )
        self.dashboard_page.hw_volume_changed.connect(
            lambda v: self._spawn(self.ble.set_volume(v))
        )
        self.dashboard_page.hw_mute_toggled.connect(self._toggle_hw_mute)
        self.dashboard_page.usb_volume_changed.connect(self._set_usb_volume)
        self.dashboard_page.usb_mute_toggled.connect(self._toggle_usb_mute)
        self.dashboard_page.bit_perfect_toggled.connect(self._on_bit_perfect_toggled)
        self.dashboard_page.eq_preset_selected.connect(
            lambda p: self._spawn(self.ble.set_eq_preset(p))
        )
        self.dashboard_page.media_action_clicked.connect(self._on_media_action)
        self.dashboard_page.quick_connect_clicked.connect(self._jump_to_ble_scan)

        # EQ page signals
        self.eq_page.preset_selected.connect(lambda p: self._spawn(self.ble.set_eq_preset(p)))
        self.eq_page.band_committed.connect(lambda b: self._spawn(self.ble.set_custom_eq_band(b)))
        self.eq_page.all_bands_applied.connect(
            lambda bands: self._spawn(self.ble.set_all_custom_eq_bands(bands))
        )
        self.eq_page.read_requested.connect(lambda: self._spawn(self.ble.refresh_custom_eq()))
        self.eq_page.meta_name_submitted.connect(
            lambda name: self._spawn(self.ble.set_custom_eq_meta(name))
        )
        self.eq_page.local_preset_saved.connect(self._on_local_preset_saved)
        self.eq_page.local_preset_deleted.connect(self._on_local_preset_deleted)

        # USB Audio page signals
        self.usb_page.volume_changed.connect(self._set_usb_volume)
        self.usb_page.mute_toggled.connect(self._toggle_usb_mute)
        self.usb_page.balance_changed.connect(self._set_usb_balance)
        self.usb_page.set_default_clicked.connect(self._set_usb_default)
        self.usb_page.refresh_sessions_clicked.connect(self._poll_usb_status)
        self.usb_page.session_volume_changed.connect(self.usb.set_session_volume)
        self.usb_page.session_mute_toggled.connect(self.usb.set_session_mute)

        # Hardware & Settings signals
        self.hardware_page.smart_light_changed.connect(
            lambda t, s: self._spawn(self.ble.set_smart_light(t, s))
        )
        self.hardware_page.prompt_tone_toggled.connect(
            lambda on: self._spawn(self.ble.set_prompt_tone(on))
        )
        self.hardware_page.ldac_selected.connect(lambda m: self._spawn(self.ble.set_ldac(m)))
        self.hardware_page.autostart_toggled.connect(self._on_autostart_toggled)
        self.hardware_page.minimize_to_tray_toggled.connect(self._on_tray_toggled)
        self.hardware_page.auto_connect_toggled.connect(self._on_autoconnect_toggled)
        self.hardware_page.keepalive_toggled.connect(self._on_keepalive_toggled)
        self.hardware_page.auto_reconnect_toggled.connect(self._on_auto_reconnect_toggled)
        self.hardware_page.hotkeys_toggled.connect(self._on_hotkeys_toggled)

        # Device & BLE signals
        self.device_page.scan_requested.connect(self._start_ble_scan)
        self.device_page.connect_requested.connect(
            lambda addr, name: self._spawn(self._connect_ble(addr, name))
        )
        self.device_page.disconnect_requested.connect(lambda: self._spawn(self.ble.disconnect()))
        self.device_page.refresh_all_requested.connect(lambda: self._spawn(self.ble.refresh_all_state()))
        self.device_page.rename_requested.connect(lambda name: self._spawn(self.ble.set_device_name(name)))
        self.device_page.a2dp_disconnect_requested.connect(lambda: self._spawn(self.ble.disconnect_a2dp()))
        self.device_page.pairing_mode_requested.connect(lambda: self._spawn(self.ble.enter_pairing_mode()))
        self.device_page.power_off_requested.connect(lambda: self._spawn(self.ble.power_off()))
        self.device_page.factory_reset_requested.connect(lambda: self._spawn(self.ble.factory_reset()))

        # Protocol Console signals
        self.console_page.raw_command_sent.connect(
            lambda op, payload: self._spawn(self.ble.send_raw_command(op, payload))
        )

        # Compact Speaker Widget signals
        self.speaker_widget.input_cycle_requested.connect(self._cycle_input_source)
        self.speaker_widget.eq_cycle_requested.connect(self._cycle_eq_preset)
        self.speaker_widget.hw_volume_committed.connect(
            lambda v: self._spawn(self.ble.set_volume(v))
        )
        self.speaker_widget.hw_mute_toggled.connect(self._toggle_hw_mute)
        self.speaker_widget.usb_volume_changed.connect(self._set_usb_volume)
        self.speaker_widget.usb_mute_toggled.connect(self._toggle_usb_mute)
        self.speaker_widget.ble_connect_clicked.connect(self._on_widget_ble_clicked)
        self.speaker_widget.expand_requested.connect(self.show_full_view)
        self.speaker_widget.pin_toggled.connect(self._on_widget_pin_toggled)
        self.speaker_widget.position_changed.connect(self._on_widget_position_changed)
        self.speaker_widget.close_requested.connect(self._on_widget_close_requested)

        # BLE client signals
        self.ble.connected_changed.connect(self._on_ble_connected_changed)
        self.ble.reconnecting_changed.connect(self._on_ble_reconnecting_changed)
        self.ble.status_message.connect(self._set_status)
        self.ble.state_updated.connect(self.apply_device_state)
        self.ble.frame_logged.connect(self.console_page.append_frame)
        self.ble.error_occurred.connect(self._on_ble_error)
        self.ble.scan_completed.connect(self._on_scan_completed)

        # Global hotkeys
        self._hotkeys.triggered.connect(self._on_hotkey_action)

    # ------------------------------------------------------------------
    # System Tray
    # ------------------------------------------------------------------
    def _setup_tray(self) -> None:
        self._tray: QSystemTrayIcon | None = None
        if not self._enable_tray:
            return
        tray = QSystemTrayIcon(create_app_icon(ACCENT_GREEN), self)
        tray.setToolTip(__app_name__)

        menu = QMenu()
        show_act = QAction("Open Full Window", menu)
        show_act.triggered.connect(self.show_full_view)
        menu.addAction(show_act)
        widget_act = QAction("Speaker Widget Mode", menu)
        widget_act.triggered.connect(self.show_speaker_widget)
        menu.addAction(widget_act)
        menu.addSeparator()

        vol_menu = menu.addMenu("Speaker Volume")
        for label, delta in (("Volume +1", 1), ("Volume −1", -1)):
            act = QAction(label, vol_menu)
            act.triggered.connect(lambda _c, d=delta: self._step_hw_volume(d))
            vol_menu.addAction(act)
        mute_act = QAction("Toggle Mute", vol_menu)
        mute_act.triggered.connect(self._toggle_hw_mute)
        vol_menu.addAction(mute_act)

        src_menu = menu.addMenu("Input Source")
        for src in InputSource:
            act = QAction(src.label, src_menu)
            act.triggered.connect(lambda _c, s=src: self._spawn(self.ble.set_input(s)))
            src_menu.addAction(act)

        eq_menu = menu.addMenu("EQ Preset")
        for preset in EqPreset:
            act = QAction(preset.label, eq_menu)
            act.triggered.connect(lambda _c, p=preset: self._spawn(self.ble.set_eq_preset(p)))
            eq_menu.addAction(act)

        menu.addSeparator()
        quit_act = QAction("Quit", menu)
        quit_act.triggered.connect(self.quit_application)
        menu.addAction(quit_act)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() or self.speaker_widget.isVisible():
                self.hide()
                self.speaker_widget.hide()
            else:
                self._restore_window()

    def _restore_window(self) -> None:
        if self.config_store.config.widget_mode:
            self.show_speaker_widget()
        else:
            self.show_full_view()

    def _restore_widget_position(self) -> None:
        x = self.config_store.config.widget_pos_x
        y = self.config_store.config.widget_pos_y
        if x is None or y is None or self._app is None:
            return
        screen = self._app.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.left(), min(avail.right() - self.speaker_widget.width(), x))
            y = max(avail.top(), min(avail.bottom() - self.speaker_widget.height(), y))
        self.speaker_widget.move(x, y)

    def show_speaker_widget(self) -> None:
        self.config_store.config.widget_mode = True
        self.config_store.save()
        self.speaker_widget.update_device_state(self.ble.state)
        self.speaker_widget.update_usb_status(
            self._last_usb_status, self.config_store.config.bit_perfect_lock
        )
        self.hide()
        self.speaker_widget.show()
        self.speaker_widget.raise_()
        self.speaker_widget.activateWindow()

    def show_full_view(self) -> None:
        self.config_store.config.widget_mode = False
        self.config_store.save()
        self.speaker_widget.hide()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_widget_pin_toggled(self, pinned: bool) -> None:
        self.config_store.config.widget_always_on_top = pinned
        self.config_store.save()

    def _on_widget_position_changed(self, x: int, y: int) -> None:
        self.config_store.config.widget_pos_x = x
        self.config_store.config.widget_pos_y = y
        self.config_store.save()

    def _on_widget_close_requested(self) -> None:
        if (
            not self._force_quit
            and self.config_store.config.minimize_to_tray
            and self._tray is not None
        ):
            self.speaker_widget.hide()
            return
        self.quit_application()

    def _on_widget_ble_clicked(self) -> None:
        if self.ble.is_connected:
            self._spawn(self.ble.disconnect())
        else:
            # Stay in Speaker Widget mode while connecting/scanning
            self._start_ble_scan_and_connect()

    def _cycle_input_source(self) -> None:
        if not self.ble.is_connected:
            return
        order = (InputSource.BLUETOOTH, InputSource.USB, InputSource.AUX)
        cur = self.ble.state.input_source
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else InputSource.BLUETOOTH
        self._spawn(self.ble.set_input(nxt))

    def _cycle_eq_preset(self) -> None:
        if not self.ble.is_connected:
            return
        order = (
            EqPreset.MUSIC,
            EqPreset.MONITOR,
            EqPreset.GAME,
            EqPreset.MOVIE,
            EqPreset.CUSTOMIZED,
        )
        cur = self.ble.state.eq_preset
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else EqPreset.MUSIC
        self._spawn(self.ble.set_eq_preset(nxt))

    # ------------------------------------------------------------------
    # Timers & Polling
    # ------------------------------------------------------------------
    def _setup_timers(self) -> None:
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(65)
        self._meter_timer.timeout.connect(self._poll_peaks)
        self._meter_timer.start()

        self._usb_timer = QTimer(self)
        self._usb_timer.setInterval(1200)
        self._usb_timer.timeout.connect(self._poll_usb_status)
        self._usb_timer.start()

    def _poll_peaks(self) -> None:
        if not self._last_usb_status.connected:
            return
        if not self.isVisible() and not self.speaker_widget.isVisible():
            return
        _, left, right = self.usb.get_peak_levels()
        self.dashboard_page.update_levels_only(left, right)
        self.usb_page.update_levels_only(left, right)
        self.speaker_widget.update_levels_only(left, right)

    def _poll_usb_status(self) -> None:
        status = self.usb.get_status(include_sessions=True)
        # Enforce bit-perfect 100% lock when enabled
        if (
            status.connected
            and self.config_store.config.bit_perfect_lock
            and status.volume_scalar < 0.995
        ):
            self.usb.set_volume(1.0)
            status.volume_scalar = 1.0
        self.apply_usb_status(status)

    def apply_usb_status(self, status: UsbAudioStatus) -> None:
        self._last_usb_status = status
        locked = self.config_store.config.bit_perfect_lock
        self.dashboard_page.update_usb_status(status, locked)
        self.usb_page.update_status(status, locked)
        self.usb_page.update_sessions(status.sessions)
        self.speaker_widget.update_usb_status(status, locked)

        if status.connected:
            tag = status.format_label if status.sample_rate > 0 else "Connected"
            prefix = "BT Audio" if status.transport == "Bluetooth" else "USB-C"
            self._usb_pill.set_status(f"{prefix}: {tag}", ACCENT_GREEN)
        else:
            self._usb_pill.set_status("USB-C: Not found", ACCENT_RED)
        self._update_header_summary()

    def apply_device_state(self, state: DeviceState) -> None:
        self.dashboard_page.update_device_state(state)
        self.eq_page.update_device_state(state)
        self.hardware_page.update_device_state(state)
        self.device_page.update_device_state(state)
        self.console_page.set_connected(state.connected)
        self.speaker_widget.update_device_state(state)
        self._update_header_summary()

    def _update_header_summary(self) -> None:
        parts: list[str] = []
        if self.ble.state.connected:
            if self.ble.state.input_source is not None:
                parts.append(self.ble.state.input_source.label)
            if self.ble.state.volume is not None:
                parts.append(f"HW Vol {self.ble.state.volume}/{self.ble.state.max_volume}")
            if self.ble.state.eq_preset is not None:
                parts.append(self.ble.state.eq_preset.label)
        elif self._last_usb_status.connected:
            pct = int(round(self._last_usb_status.volume_scalar * 100))
            parts.append(f"USB {pct}%")
        self._header_summary.setText("  •  ".join(parts) if parts else "Ready")

    # ------------------------------------------------------------------
    # Async task helpers (delegated to BLE MTA worker thread)
    # ------------------------------------------------------------------
    def _spawn(self, coro: Coroutine) -> None:
        self.ble.run_async(coro)

    def _attempt_autoconnect(self) -> None:
        addr = self.config_store.config.last_ble_address
        name = self.config_store.config.last_ble_name
        if addr and not self.ble.is_connected:
            self._spawn(self._connect_ble(addr, name))

    async def _connect_ble(self, address: str, name: str) -> None:
        await self.ble.connect(address, name)

    def _start_ble_scan(self) -> None:
        self.device_page.set_scanning(True)
        self._spawn(self.ble.scan(5.0))

    def _start_ble_scan_and_connect(self) -> None:
        addr = self.config_store.config.last_ble_address
        name = self.config_store.config.last_ble_name
        self.device_page.set_scanning(not bool(addr))
        self._spawn(self.ble.connect_or_scan(addr, name))

    def _on_scan_completed(self, devices: list[ScannedDevice]) -> None:
        self.device_page.set_scanning(False)
        self.device_page.set_scanned_devices(devices)

    def _on_ble_reconnecting_changed(self, reconnecting: bool) -> None:
        self.speaker_widget.set_ble_reconnecting(reconnecting)
        if reconnecting and not self.ble.is_connected:
            self._ble_pill.set_status("BLE: Reconnecting…", ACCENT_AMBER)
        elif not self.ble.is_connected:
            self._ble_pill.set_status("BLE: Disconnected", "#6B7280")

    def _on_ble_connected_changed(self, connected: bool, address: str) -> None:
        self.speaker_widget.set_ble_connected(connected, self.ble.keepalive_enabled)
        if connected:
            if address:
                self.config_store.config.last_ble_address = address
                if self.ble.state.device_name:
                    self.config_store.config.last_ble_name = self.ble.state.device_name
                self.config_store.save()
            pill_label = "BLE: Connected (Keep-Alive)" if self.ble.keepalive_enabled else "BLE: Connected"
            self._ble_pill.set_status(pill_label, ACCENT_BLUE)
            self._header_action_btn.setText("Disconnect BLE")
            self._header_action_btn.setObjectName("")
            if self._tray is not None:
                self._tray.setIcon(create_app_icon(ACCENT_BLUE))
        else:
            self._ble_pill.set_status("BLE: Disconnected", "#6B7280")
            self._header_action_btn.setText("Connect BLE")
            self._header_action_btn.setObjectName("PrimaryButton")
            if self._tray is not None:
                self._tray.setIcon(create_app_icon("#6B7280"))
        self._header_action_btn.style().unpolish(self._header_action_btn)
        self._header_action_btn.style().polish(self._header_action_btn)

    def _on_ble_error(self, message: str) -> None:
        self._set_status(message)

    def _set_status(self, message: str) -> None:
        self._status_label.setText(message)

    def _on_header_action_clicked(self) -> None:
        if self.ble.is_connected:
            self._spawn(self.ble.disconnect())
        else:
            self._jump_to_ble_scan()

    def _jump_to_ble_scan(self) -> None:
        self._nav_buttons[4].setChecked(True)
        self.stack.setCurrentIndex(4)
        self._start_ble_scan_and_connect()

    # ------------------------------------------------------------------
    # Control actions
    # ------------------------------------------------------------------
    def _set_usb_volume(self, scalar: float) -> None:
        if self.config_store.config.bit_perfect_lock:
            return
        self.usb.set_volume(scalar)

    def _toggle_usb_mute(self) -> None:
        self.usb.set_mute(not self._last_usb_status.muted)
        self._poll_usb_status()

    def _set_usb_balance(self, balance: float) -> None:
        self.usb.set_balance(balance)

    def _set_usb_default(self) -> None:
        if self.usb.set_as_default():
            self._set_status("EDIFIER M60 set as Windows default playback device.")
        else:
            self._set_status("Could not change default playback device automatically — use Windows Sound Settings.")
        self._poll_usb_status()

    def _on_bit_perfect_toggled(self, enabled: bool) -> None:
        self.config_store.config.bit_perfect_lock = enabled
        self.config_store.save()
        if enabled:
            self.usb.set_volume(1.0)
            self._set_status("Bit-Perfect Lock enabled — Windows USB-C volume locked at 100%.")
        else:
            self._set_status("Bit-Perfect Lock disabled.")
        self.dashboard_page.set_bit_perfect_checked(enabled)
        self._poll_usb_status()

    def _step_hw_volume(self, delta: int) -> None:
        if self.ble.is_connected and self.ble.state.volume is not None:
            max_v = self.ble.state.max_volume or M60_MAX_VOLUME
            target = max(0, min(max_v, self.ble.state.volume + delta))
            self._spawn(self.ble.set_volume(target))
            return
        # Seamless USB-C / Windows audio fallback when BLE is offline.
        if self._last_usb_status.connected and not self.config_store.config.bit_perfect_lock:
            step = 0.04 * (1 if delta >= 0 else -1)
            target_scalar = max(0.0, min(1.0, self._last_usb_status.volume_scalar + step))
            self.usb.set_volume(target_scalar)
            self._poll_usb_status()
            pct = int(round(target_scalar * 100))
            self._set_status(f"BLE offline — adjusted Windows {self._last_usb_status.transport or 'USB-C'} volume to {pct}%.")

    def _toggle_hw_mute(self) -> None:
        if self.ble.is_connected and self.ble.state.volume is not None:
            if self.ble.state.volume > 0:
                self.config_store.config.last_hw_volume_before_mute = self.ble.state.volume
                self.config_store.save()
                self._spawn(self.ble.set_volume(0))
            else:
                restore = max(1, min(self.ble.state.max_volume, self.config_store.config.last_hw_volume_before_mute))
                self._spawn(self.ble.set_volume(restore))
            return
        # Seamless USB-C / Windows audio fallback when BLE is offline.
        if self._last_usb_status.connected:
            new_muted = not self._last_usb_status.muted
            self.usb.set_mute(new_muted)
            self._poll_usb_status()
            self._set_status(
                f"BLE offline — Windows {self._last_usb_status.transport or 'USB-C'} audio "
                f"{'muted' if new_muted else 'unmuted'}."
            )

    def _on_media_action(self, action: MediaAction) -> None:
        if self.ble.is_connected and self.ble.state.input_source == InputSource.BLUETOOTH:
            self._spawn(self.ble.send_media_action(action))
        else:
            send_windows_media_key(action)

    def _on_local_preset_saved(self, preset: SavedEqPreset) -> None:
        self.config_store.upsert_preset(preset)
        self.eq_page.set_saved_presets(self.config_store.config.saved_eq_presets)
        self._set_status(f"Saved custom EQ preset '{preset.name}' locally.")

    def _on_local_preset_deleted(self, name: str) -> None:
        if self.config_store.delete_preset(name):
            self.eq_page.set_saved_presets(self.config_store.config.saved_eq_presets)
            self._set_status(f"Deleted local EQ preset '{name}'.")

    def _on_autostart_toggled(self, enabled: bool) -> None:
        ok = set_autostart_enabled(enabled)
        if ok:
            self._set_status("Autostart with Windows enabled." if enabled else "Autostart with Windows disabled.")
        else:
            self._set_status("Failed to update Windows startup registry entry.")

    def _on_tray_toggled(self, enabled: bool) -> None:
        self.config_store.config.minimize_to_tray = enabled
        self.config_store.save()

    def _on_autoconnect_toggled(self, enabled: bool) -> None:
        self.config_store.config.auto_connect_ble = enabled
        self.config_store.save()

    def _on_keepalive_toggled(self, enabled: bool) -> None:
        self.config_store.config.ble_keepalive_enabled = enabled
        self.config_store.save()
        self.ble.keepalive_enabled = enabled
        if self.ble.is_connected:
            pill_label = "BLE: Connected (Keep-Alive)" if enabled else "BLE: Connected"
            self._ble_pill.set_status(pill_label, ACCENT_BLUE)
            self.speaker_widget.set_ble_connected(True, enabled)
        self._set_status("BLE Keep-Alive heartbeat enabled." if enabled else "BLE Keep-Alive heartbeat disabled.")

    def _on_auto_reconnect_toggled(self, enabled: bool) -> None:
        self.config_store.config.ble_auto_reconnect = enabled
        self.config_store.save()
        self.ble.auto_reconnect_enabled = enabled
        self._set_status("BLE Auto-Reconnect enabled." if enabled else "BLE Auto-Reconnect disabled.")

    def _on_hotkeys_toggled(self, enabled: bool) -> None:
        self.config_store.config.global_hotkeys_enabled = enabled
        self.config_store.save()
        if not self._enable_hotkeys or self._app is None:
            return
        if enabled:
            failed = self._hotkeys.register_all(self._app)
            if failed:
                self._set_status(f"Global hotkeys partially registered; in use: {', '.join(failed)}")
            else:
                self._set_status("Global hotkeys enabled.")
        else:
            self._hotkeys.unregister_all()
            self._set_status("Global hotkeys disabled.")

    def _on_hotkey_action(self, action: str) -> None:
        if action == "vol_up":
            self._step_hw_volume(1)
        elif action == "vol_down":
            self._step_hw_volume(-1)
        elif action == "vol_mute":
            self._toggle_hw_mute()
        elif action == "input_bt" and self.ble.is_connected:
            self._spawn(self.ble.set_input(InputSource.BLUETOOTH))
        elif action == "input_usb" and self.ble.is_connected:
            self._spawn(self.ble.set_input(InputSource.USB))
        elif action == "input_aux" and self.ble.is_connected:
            self._spawn(self.ble.set_input(InputSource.AUX))

    # ------------------------------------------------------------------
    # Lifecycle & Shutdown
    # ------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        if (
            not self._force_quit
            and self.config_store.config.minimize_to_tray
            and self._tray is not None
        ):
            self.hide()
            self._tray.showMessage(
                __app_name__,
                "Still running in the system tray. Right-click the speaker icon to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            event.ignore()
            return
        self.shutdown_resources()
        event.accept()

    def shutdown_resources(self) -> None:
        if self._shut_down:
            return
        self._shut_down = True
        self._meter_timer.stop()
        self._usb_timer.stop()
        if self._app is not None:
            self._hotkeys.shutdown(self._app)
        if self._tray is not None:
            self._tray.hide()
        self.speaker_widget.hide()
        self.speaker_widget.close()
        self.ble.stop_worker()

    def quit_application(self) -> None:
        self._force_quit = True
        self.shutdown_resources()
        if self._app is not None:
            self._app.quit()
