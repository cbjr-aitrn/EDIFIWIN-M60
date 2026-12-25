"""Entry point for Edifier M60 Control (Windows 11 Desktop App)."""

from __future__ import annotations

import argparse
import ctypes
import faulthandler
import os
from pathlib import Path
import sys
import traceback

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from edifier_m60 import __app_name__

APP_USER_MODEL_ID = "EdifierM60Control.Desktop.App.1"
IPC_SERVER_NAME = "EdifierM60Control_IPC_v1"


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def _setup_crash_logging():
    """Best-effort faulthandler/exception logging to %APPDATA%\\EdifierM60Control\\crash.log."""
    log_handle = None
    try:
        base = os.environ.get("APPDATA")
        log_dir = Path(base) / "EdifierM60Control" if base else Path.home() / ".edifier_m60_control"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_handle = open(log_dir / "crash.log", "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=log_handle, all_threads=True)

        def _excepthook(exc_type, exc_value, exc_tb):
            if log_handle is not None:
                traceback.print_exception(exc_type, exc_value, exc_tb, file=log_handle)
                log_handle.flush()
            sys.__excepthook__(exc_type, exc_value, exc_tb)

        sys.excepthook = _excepthook
    except Exception:
        log_handle = None
    return log_handle


def _notify_existing_instance(command: str) -> bool:
    """If another instance is already running, send it a command and return True."""
    socket = QLocalSocket()
    socket.connectToServer(IPC_SERVER_NAME)
    if not socket.waitForConnected(400):
        return False
    socket.write(command.encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(400)
    socket.disconnectFromServer()
    return True


def _run_self_check() -> int:
    """Smoke-test critical frozen imports, BLE backend, WASAPI, and UI construction."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from edifier_m60 import ble_client, config, protocol, usb_audio
    from edifier_m60.ui.main_window import MainWindow
    from edifier_m60.ui.speaker_widget import SpeakerWidgetWindow
    import tempfile

    assert protocol.build_frame(0x66) == bytes.fromhex("AA EC 66 00 00 FC")
    assert ble_client.HAS_BLEAK is True, "Bleak WinRT backend failed to import"
    assert usb_audio.HAS_WASAPI is True, "WASAPI/pycaw/comtypes failed to import"

    app = QApplication.instance() or QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as td:
        store = config.ConfigStore(Path(td) / "cfg.json")
        win = MainWindow(
            app=app,
            config_store=store,
            enable_tray=False,
            enable_hotkeys=False,
            enable_autoconnect=False,
        )
        assert isinstance(win.speaker_widget, SpeakerWidgetWindow)
        win.shutdown_resources()

    print("SELF_CHECK_OK", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__app_name__)
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start hidden in the Windows system tray.",
    )
    parser.add_argument(
        "--widget",
        action="store_true",
        help="Start in compact speaker widget view mode.",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Verify bundled dependencies and UI construction, then exit.",
    )
    args = parser.parse_args(argv)

    if args.self_check:
        return _run_self_check()

    _set_windows_app_id()
    log_handle = _setup_crash_logging()

    # High-DPI crisp scaling on Windows 11
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setQuitOnLastWindowClosed(False)

    from edifier_m60.ui.theme import ACCENT_BLUE, create_app_icon
    app.setWindowIcon(create_app_icon(ACCENT_BLUE))

    # Single-instance guard: focus existing window instead of spawning duplicates
    if _notify_existing_instance("WIDGET" if args.widget else "SHOW"):
        return 0

    from edifier_m60.ui.main_window import MainWindow

    window = MainWindow(app=app)

    QLocalServer.removeServer(IPC_SERVER_NAME)
    ipc_server = QLocalServer(app)
    ipc_server.listen(IPC_SERVER_NAME)

    def _on_new_connection() -> None:
        while ipc_server.hasPendingConnections():
            conn = ipc_server.nextPendingConnection()
            if conn is None:
                continue

            def _handle_ready_read(sock=conn) -> None:
                msg = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip().upper()
                if msg == "WIDGET":
                    window.show_speaker_widget()
                else:
                    window._restore_window()
                sock.disconnectFromServer()
                sock.deleteLater()

            conn.readyRead.connect(_handle_ready_read)

    ipc_server.newConnection.connect(_on_new_connection)

    def _cleanup() -> None:
        try:
            ipc_server.close()
            QLocalServer.removeServer(IPC_SERVER_NAME)
        except Exception:
            pass
        window.shutdown_resources()

    app.aboutToQuit.connect(_cleanup)

    if args.minimized and window._tray is not None:
        window.hide()
    elif args.widget or window.config_store.config.widget_mode:
        window.show_speaker_widget()
    else:
        window.show()

    exit_code = app.exec()
    if log_handle is not None:
        try:
            faulthandler.disable()
            log_handle.close()
        except Exception:
            pass
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
