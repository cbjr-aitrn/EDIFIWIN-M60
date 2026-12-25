"""Async BLE GATT client for the Edifier M60 using Bleak (Windows WinRT)."""

from __future__ import annotations

import asyncio
import ctypes
from dataclasses import dataclass
import sys
import threading
import time
from typing import Any, Coroutine

from PySide6.QtCore import QObject, Signal

from .protocol import (
    ADV_SERVICE_UUID,
    CHAR_NOTIFY_UUID,
    CHAR_WRITE_UUID,
    GATT_SERVICE_UUID,
    NO_ACK_OPCODES,
    OP_A2DP_DISCONNECT,
    OP_CUSTOM_EQ_SET_BAND,
    OP_EQ_PRESET_SET,
    OP_FACTORY_RESET,
    OP_INPUT_SET,
    OP_LDAC_SET,
    OP_MEDIA_ACTION,
    OP_NAME_SET,
    OP_PAIRING_MODE,
    OP_POWER_OFF,
    OP_PROMPT_TONE_SET,
    OP_SMART_LIGHT_SET,
    OP_VOLUME_SET,
    DeviceState,
    EqBand,
    EqPreset,
    FrameBuffer,
    InputSource,
    LdacMode,
    MediaAction,
    ParsedFrame,
    SmartLightSensitivity,
    SmartLightTimer,
    apply_frame_to_state,
    build_frame,
    cmd_disconnect_a2dp,
    cmd_factory_reset,
    cmd_get_a2dp_state,
    cmd_get_audio_decoding,
    cmd_get_capabilities,
    cmd_get_classic_addr,
    cmd_get_custom_eq,
    cmd_get_eq_preset,
    cmd_get_firmware,
    cmd_get_input,
    cmd_get_ldac,
    cmd_get_name,
    cmd_get_prompt_tone,
    cmd_get_smart_light,
    cmd_get_volume,
    cmd_media_action,
    cmd_pairing_mode,
    cmd_power_off,
    cmd_set_custom_eq_band,
    cmd_set_custom_eq_meta,
    cmd_set_eq_preset,
    cmd_set_input,
    cmd_set_ldac,
    cmd_set_name,
    cmd_set_prompt_tone,
    cmd_set_smart_light,
    cmd_set_volume,
    describe_tx_frame,
)

try:
    from bleak import BleakClient, BleakScanner

    HAS_BLEAK = True
except Exception:
    BleakClient = None  # type: ignore[assignment,misc]
    BleakScanner = None  # type: ignore[assignment,misc]
    HAS_BLEAK = False


EDIFIER_MFG_COMPANY_ID = 0x07E0  # 2016 decimal


@dataclass
class ScannedDevice:
    address: str
    name: str
    rssi: int
    is_edifier_match: bool
    service_uuids: list[str]
    is_m60_exact: bool = False


class EdifierBleClient(QObject):
    """Thread-safe BLE client running on a dedicated COM MTA worker thread.

    Running Bleak/WinRT on a genuine COM MTA thread completely avoids the
    PySide6 STA timer callback bug in bleak's ``assert_mta()`` that caused
    ``_ctypes.pyd`` access violations under ``qasync``.
    """

    connected_changed = Signal(bool, str)
    reconnecting_changed = Signal(bool)
    status_message = Signal(str)
    state_updated = Signal(object)  # DeviceState
    frame_logged = Signal(str, bytes, str)  # ("TX" | "RX", raw_bytes, summary)
    error_occurred = Signal(str)
    scan_completed = Signal(list)  # list[ScannedDevice]

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.state = DeviceState()
        self.keepalive_enabled: bool = True
        self.keepalive_interval_sec: int = 45
        self.auto_reconnect_enabled: bool = False
        self._client: Any = None
        self._write_char: Any = None
        self._write_with_response: bool = False
        self._frame_buffer = FrameBuffer()
        self._cmd_lock: asyncio.Lock | None = None
        self._pending_opcode: int | None = None
        self._pending_future: asyncio.Future[ParsedFrame] | None = None
        self._intentional_disconnect = False
        self._connecting = False
        self._last_connected_address: str = ""
        self._last_connected_name: str = ""
        self._last_tx_monotonic: float = 0.0
        self._keepalive_task: asyncio.Task | None = None
        self._reconnect_task: asyncio.Task | None = None

        self._loop: asyncio.AbstractEventLoop | None = None
        self._worker_thread: threading.Thread | None = None
        self._loop_ready = threading.Event()
        self._worker_lock = threading.Lock()
        self._stopping = False

    @property
    def is_connected(self) -> bool:
        return bool(self._client is not None and getattr(self._client, "is_connected", False))

    @property
    def has_bleak(self) -> bool:
        return HAS_BLEAK

    # -----------------------------------------------------------------------
    # Dedicated COM MTA asyncio worker thread
    # -----------------------------------------------------------------------
    def start_worker(self) -> None:
        with self._worker_lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._stopping = False
            self._loop_ready.clear()
            t = threading.Thread(target=self._worker_main, name="EdifierBleWorker", daemon=True)
            self._worker_thread = t
            t.start()
        self._loop_ready.wait(timeout=5.0)

    def _worker_main(self) -> None:
        com_initialized = False
        if sys.platform == "win32":
            try:
                # COINIT_MULTITHREADED = 0x0
                hr = ctypes.windll.ole32.CoInitializeEx(None, 0x0)
                com_initialized = hr in (0, 1)  # S_OK or S_FALSE
            except Exception:
                pass
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._cmd_lock = asyncio.Lock()
        self._loop_ready.set()
        try:
            loop.run_forever()
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            finally:
                loop.close()
                self._loop = None
                self._cmd_lock = None
                if com_initialized and sys.platform == "win32":
                    try:
                        ctypes.windll.ole32.CoUninitialize()
                    except Exception:
                        pass

    def run_async(self, coro: Coroutine[Any, Any, Any]):
        """Schedule a coroutine on the dedicated MTA BLE worker loop."""
        if self._stopping:
            coro.close()
            return None
        self.start_worker()
        loop = self._loop
        if loop is None or loop.is_closed():
            coro.close()
            return None
        fut = asyncio.run_coroutine_threadsafe(coro, loop)

        def _on_done(f) -> None:
            try:
                f.result()
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                self.error_occurred.emit(f"BLE background task error: {exc}")

        fut.add_done_callback(_on_done)
        return fut

    def _cancel_bg_tasks(self, *, cancel_keepalive: bool = True, cancel_reconnect: bool = True) -> None:
        if cancel_keepalive and self._keepalive_task is not None and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        if cancel_keepalive:
            self._keepalive_task = None
        if cancel_reconnect and self._reconnect_task is not None and not self._reconnect_task.done():
            self._reconnect_task.cancel()
        if cancel_reconnect:
            self._reconnect_task = None

    def _start_keepalive(self) -> None:
        self._cancel_bg_tasks(cancel_keepalive=True, cancel_reconnect=False)
        loop = self._loop
        if loop is not None and not loop.is_closed():
            self._keepalive_task = loop.create_task(self._keepalive_loop())

    async def _keepalive_loop(self) -> None:
        try:
            while not self._stopping and self.is_connected:
                interval = max(10, min(180, int(self.keepalive_interval_sec)))
                await asyncio.sleep(interval)
                if self._stopping or not self.is_connected:
                    break
                if not self.keepalive_enabled or self._connecting:
                    continue
                if time.monotonic() - self._last_tx_monotonic < (interval - 5):
                    continue
                await self._safe_query(cmd_get_volume(), 0x66, timeout=2.5)
        except asyncio.CancelledError:
            pass

    def _start_reconnect(self) -> None:
        if (
            self._stopping
            or self._intentional_disconnect
            or not self.auto_reconnect_enabled
            or not self._last_connected_address
        ):
            return
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        loop = self._loop
        if loop is not None and not loop.is_closed():
            self._reconnect_task = loop.create_task(self._reconnect_loop())

    async def _reconnect_loop(self) -> None:
        delays = (10, 20, 30)
        self.reconnecting_changed.emit(True)
        try:
            for attempt, delay in enumerate(delays, start=1):
                if self._stopping or self._intentional_disconnect or not self.auto_reconnect_enabled:
                    break
                self.status_message.emit(
                    f"BLE link dropped — retrying in {delay} s ({attempt}/{len(delays)})…"
                )
                await asyncio.sleep(delay)
                if self._stopping or self._intentional_disconnect or not self.auto_reconnect_enabled:
                    break
                if self.is_connected:
                    break
                ok = await self.connect(
                    self._last_connected_address,
                    self._last_connected_name,
                    silent_errors=True,
                )
                if ok:
                    return
            if not self._stopping and not self._intentional_disconnect and not self.is_connected:
                self.status_message.emit(
                    "BLE reconnect stopped after 3 attempts. Click Connect BLE when speaker is awake."
                )
        except asyncio.CancelledError:
            pass
        finally:
            self.reconnecting_changed.emit(False)
            self._reconnect_task = None

    def stop_worker(self, timeout: float = 4.0) -> None:
        with self._worker_lock:
            if self._stopping:
                return
            self._stopping = True
            loop = self._loop
            thread = self._worker_thread
            self._worker_thread = None

        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._cancel_bg_tasks)
            except Exception:
                pass
            if self.is_connected:
                try:
                    disc_fut = asyncio.run_coroutine_threadsafe(self.disconnect(), loop)
                    disc_fut.result(timeout=min(2.5, timeout))
                except Exception:
                    pass
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:
                pass

        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    async def scan(self, timeout: float = 6.0) -> list[ScannedDevice]:
        if not HAS_BLEAK:
            self.error_occurred.emit("Bleak BLE library is not installed.")
            return []
        # Never run active scans alongside a background reconnect loop.
        self._cancel_bg_tasks(cancel_keepalive=False, cancel_reconnect=True)
        self.reconnecting_changed.emit(False)
        self.status_message.emit(f"Scanning for Edifier M60 over BLE ({timeout:.0f} s)…")
        found: list[ScannedDevice] = []
        try:
            devices_and_adv = await BleakScanner.discover(timeout=timeout, return_adv=True)
            for dev, adv in devices_and_adv.values():
                uuids = [u.lower() for u in (adv.service_uuids or [])]
                raw_name = (dev.name or adv.local_name or "").strip()
                name_upper = raw_name.upper()
                mfg = adv.manufacturer_data or {}

                is_m60_exact = (
                    ADV_SERVICE_UUID.lower() in uuids
                    or GATT_SERVICE_UUID.lower() in uuids
                    or "M60" in name_upper
                )
                is_match = (
                    is_m60_exact
                    or "EDIFIER" in name_upper
                    or EDIFIER_MFG_COMPANY_ID in mfg
                )
                display_name = raw_name or ("EDIFIER M60 (BLE)" if is_m60_exact else "(Unnamed BLE Device)")
                rssi = int(getattr(adv, "rssi", -999) or -999)
                found.append(
                    ScannedDevice(
                        address=dev.address,
                        name=display_name,
                        rssi=rssi,
                        is_edifier_match=is_match,
                        service_uuids=uuids,
                        is_m60_exact=is_m60_exact,
                    )
                )
            found.sort(key=lambda d: (not d.is_m60_exact, not d.is_edifier_match, -d.rssi))
            exact = sum(1 for d in found if d.is_m60_exact)
            matches = sum(1 for d in found if d.is_edifier_match)
            if exact:
                self.status_message.emit(f"Scan complete — found Edifier M60 ({exact} match(es)).")
            elif matches:
                self.status_message.emit(
                    f"Scan complete — found {matches} Edifier device(s), no exact M60 UUID match."
                )
            else:
                self.status_message.emit(
                    f"Scan complete — {len(found)} BLE device(s), no obvious M60 match. "
                    "Ensure phone ConneX app is closed and tap speaker to wake BLE."
                )
        except Exception as exc:
            msg = f"BLE scan failed: {exc}"
            self.error_occurred.emit(msg)
            self.status_message.emit(msg)
        self.scan_completed.emit(found)
        return found

    async def scan_and_connect(self, timeout: float = 5.0) -> bool:
        """Scan for BLE devices and auto-connect to the strongest exact Edifier M60 match."""
        devices = await self.scan(timeout=timeout)
        m60_matches = [d for d in devices if d.is_m60_exact]
        if not m60_matches:
            self.status_message.emit(
                "No Edifier M60 BLE advertisement found. Select a device manually or tap the speaker to wake BLE."
            )
            return False
        best = m60_matches[0]
        return await self.connect(best.address, best.name)

    async def _close_ble_client(self, client: Any, *, stop_notify: bool = True) -> None:
        if client is None:
            return
        if stop_notify:
            try:
                if getattr(client, "is_connected", False):
                    await client.stop_notify(CHAR_NOTIFY_UUID)
            except Exception:
                pass
        try:
            await client.disconnect()
        except Exception:
            pass

    async def connect_or_scan(self, saved_address: str = "", saved_name: str = "") -> bool:
        """Cancel background reconnect; try direct connect once, then scan-and-connect."""
        self._cancel_bg_tasks(cancel_keepalive=False, cancel_reconnect=True)
        self.reconnecting_changed.emit(False)
        addr = saved_address.strip()
        if addr:
            ok = await self.connect(addr, saved_name, silent_errors=True)
            if ok:
                return True
            self.status_message.emit(
                "Saved BLE address unavailable — scanning for Edifier M60…"
            )
        return await self.scan_and_connect(5.0)

    async def connect(self, address: str, name_hint: str = "", *, silent_errors: bool = False) -> bool:
        if not HAS_BLEAK:
            if not silent_errors:
                self.error_occurred.emit("Bleak BLE library is not installed.")
            return False
        if self._connecting:
            return False
        address = address.strip()
        if not address:
            if not silent_errors:
                self.error_occurred.emit("No BLE address provided.")
            return False

        self._connecting = True
        self._intentional_disconnect = False
        if not silent_errors:
            self._cancel_bg_tasks(cancel_keepalive=True, cancel_reconnect=True)
            self.reconnecting_changed.emit(False)
        else:
            self._cancel_bg_tasks(cancel_keepalive=True, cancel_reconnect=False)

        client: Any = None
        notify_started = False
        try:
            if self.is_connected:
                await self.disconnect()
                self._intentional_disconnect = False

            self.status_message.emit(f"Connecting to {name_hint or address}…")
            # Connect directly by address — avoids pre-connect active BLE scans that
            # destabilize the M60's dual-mode Bluetooth radio.
            client = BleakClient(
                address,
                disconnected_callback=self._on_disconnected,
                timeout=12.0,
            )
            await client.connect()

            # Locate Edifier M60 GATT control service & characteristics
            services = client.services
            service = services.get_service(GATT_SERVICE_UUID)
            if service is None:
                for s in services:
                    if s.uuid.lower() == GATT_SERVICE_UUID.lower():
                        service = s
                        break
            if service is None:
                await self._close_ble_client(client, stop_notify=False)
                client = None
                msg = (
                    "Connected, but Edifier M60 control service (4809f601) was not exposed. "
                    "The speaker's BLE radio may be asleep — close the phone ConneX app, "
                    "start audio playback or tap the speaker, then reconnect."
                )
                if not silent_errors:
                    self.error_occurred.emit(msg)
                self.status_message.emit("M60 control service unavailable (BLE asleep)")
                return False

            notify_char = service.get_characteristic(CHAR_NOTIFY_UUID)
            write_char = service.get_characteristic(CHAR_WRITE_UUID)
            if notify_char is None or write_char is None:
                await self._close_ble_client(client, stop_notify=False)
                client = None
                if not silent_errors:
                    self.error_occurred.emit(
                        "M60 control service found, but required characteristics (48090001/0002) are missing."
                    )
                return False

            props = set(write_char.properties or [])
            self._write_with_response = "write-without-response" not in props
            self._write_char = write_char
            self._client = client
            self._frame_buffer.clear()

            await client.start_notify(notify_char.uuid, self._on_notification)
            notify_started = True

            self.state.connected = True
            self.state.ble_address = address
            self._last_connected_address = address
            self._last_tx_monotonic = time.monotonic()
            if name_hint:
                self._last_connected_name = name_hint
            if name_hint and not self.state.device_name:
                self.state.device_name = name_hint

            current = asyncio.current_task()
            if (
                self._reconnect_task is not None
                and self._reconnect_task is not current
                and not self._reconnect_task.done()
            ):
                self._reconnect_task.cancel()
                self._reconnect_task = None
            self.reconnecting_changed.emit(False)

            self.connected_changed.emit(True, address)
            self.state_updated.emit(self.state)
            self.status_message.emit(f"BLE connected to {address} — reading speaker state…")

            await self.refresh_all_state()
            if self.state.device_name:
                self._last_connected_name = self.state.device_name
            if self.keepalive_enabled:
                self._start_keepalive()
            self.status_message.emit(
                f"Connected to {self.state.device_name or 'EDIFIER M60'}"
                + (f" (v{self.state.firmware_version})" if self.state.firmware_version else "")
            )
            return True
        except Exception as exc:
            # Always release the WinRT GATT handle so the M60's single BLE slot isn't wedged.
            if client is not None:
                await self._close_ble_client(client, stop_notify=notify_started)
            self._cleanup_local()
            if not silent_errors:
                msg = f"BLE connection failed: {exc}"
                self.error_occurred.emit(msg)
                self.status_message.emit(msg)
            return False
        finally:
            self._connecting = False

    async def disconnect(self) -> None:
        self._intentional_disconnect = True
        self._cancel_bg_tasks()
        self.reconnecting_changed.emit(False)
        client = self._client
        # Clear local state BEFORE awaiting disconnect so _on_disconnected ignores it as stale.
        self._cleanup_local()
        await self._close_ble_client(client, stop_notify=True)
        self.connected_changed.emit(False, "")
        self.state_updated.emit(self.state)
        self.status_message.emit("BLE disconnected.")

    def _cleanup_local(self) -> None:
        self._client = None
        self._write_char = None
        self._frame_buffer.clear()
        self.state.connected = False
        if self._pending_future is not None and not self._pending_future.done():
            self._pending_future.cancel()
        self._pending_future = None
        self._pending_opcode = None

    def _on_disconnected(self, disconnected_client: Any) -> None:
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._handle_disconnect_on_loop, disconnected_client)
                return
            except Exception:
                pass

    def _handle_disconnect_on_loop(self, disconnected_client: Any) -> None:
        # Ignore stale disconnect callbacks from a previous BleakClient instance.
        if disconnected_client is not self._client:
            return
        was_intentional = self._intentional_disconnect
        self._cancel_bg_tasks(cancel_keepalive=True, cancel_reconnect=False)
        self._cleanup_local()
        self.connected_changed.emit(False, "")
        self.state_updated.emit(self.state)
        if not was_intentional:
            if self.auto_reconnect_enabled and self._last_connected_address and not self._stopping:
                self._start_reconnect()
            else:
                self.status_message.emit("BLE link disconnected.")

    def _on_notification(self, _sender: Any, data: bytearray) -> None:
        frames = self._frame_buffer.feed(data)
        for frame in frames:
            summary = apply_frame_to_state(frame, self.state)
            self.frame_logged.emit("RX", frame.raw, summary)
            self.state_updated.emit(self.state)

            if (
                self._pending_future is not None
                and not self._pending_future.done()
                and self._pending_opcode == frame.opcode
            ):
                self._pending_future.set_result(frame)

    async def send_frame(
        self,
        frame_bytes: bytes,
        opcode: int,
        *,
        expect_reply: bool = True,
        timeout: float = 3.0,
    ) -> ParsedFrame | None:
        if not self.is_connected or self._client is None or self._write_char is None:
            raise RuntimeError("Not connected to Edifier M60 over BLE.")

        if self._cmd_lock is None:
            self._cmd_lock = asyncio.Lock()
        async with self._cmd_lock:
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[ParsedFrame] | None = None
            if expect_reply and opcode not in NO_ACK_OPCODES:
                fut = loop.create_future()
                self._pending_opcode = opcode
                self._pending_future = fut

            self._last_tx_monotonic = time.monotonic()
            self.frame_logged.emit("TX", frame_bytes, describe_tx_frame(frame_bytes))
            try:
                await self._client.write_gatt_char(
                    self._write_char.uuid,
                    frame_bytes,
                    response=self._write_with_response,
                )
                if fut is None:
                    return None
                return await asyncio.wait_for(fut, timeout=timeout)
            finally:
                if self._pending_future is fut:
                    self._pending_future = None
                    self._pending_opcode = None

    async def _safe_query(self, frame_bytes: bytes, opcode: int, timeout: float = 2.5) -> ParsedFrame | None:
        try:
            return await self.send_frame(frame_bytes, opcode, expect_reply=True, timeout=timeout)
        except Exception:
            return None

    async def refresh_all_state(self) -> None:
        if not self.is_connected:
            return
        queries = [
            (cmd_get_capabilities(), 0xD8),
            (cmd_get_name(), 0xC9),
            (cmd_get_firmware(), 0xC6),
            (cmd_get_classic_addr(), 0xC8),
            (cmd_get_input(), 0x61),
            (cmd_get_volume(), 0x66),
            (cmd_get_eq_preset(), 0xD5),
            (cmd_get_custom_eq(), 0x43),
            (cmd_get_ldac(), 0x48),
            (cmd_get_prompt_tone(), 0x86),
            (cmd_get_smart_light(), 0x84),
            (cmd_get_audio_decoding(), 0x68),
            (cmd_get_a2dp_state(), 0xC3),
        ]
        for frame, op in queries:
            if not self.is_connected:
                break
            await self._safe_query(frame, op)
            await asyncio.sleep(0.06)

    # -----------------------------------------------------------------------
    # High-level speaker controls
    # -----------------------------------------------------------------------
    async def set_input(self, source: InputSource) -> bool:
        try:
            await self.send_frame(cmd_set_input(source), OP_INPUT_SET, expect_reply=True, timeout=3.0)
            self.state.input_source = source
            self.state_updated.emit(self.state)
            self.status_message.emit(f"Switching input to {source.label}…")
            # M60 needs ~2.5 s to settle after an input switch before read-back.
            await asyncio.sleep(2.5)
            if self.is_connected:
                await self._safe_query(cmd_get_input(), 0x61)
                await self._safe_query(cmd_get_audio_decoding(), 0x68)
                self.status_message.emit(f"Input set to {source.label}.")
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to switch input: {exc}")
            return False

    async def set_volume(self, level: int) -> bool:
        clamped = max(0, min(self.state.max_volume, int(level)))
        try:
            await self.send_frame(
                cmd_set_volume(clamped, self.state.max_volume),
                OP_VOLUME_SET,
                expect_reply=True,
                timeout=2.5,
            )
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to set speaker volume: {exc}")
            return False

    async def set_eq_preset(self, preset: EqPreset) -> bool:
        try:
            await self.send_frame(cmd_set_eq_preset(preset), OP_EQ_PRESET_SET, expect_reply=True)
            self.state.eq_preset = preset
            self.state_updated.emit(self.state)
            await self._safe_query(cmd_get_eq_preset(), 0xD5)
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to set EQ preset: {exc}")
            return False

    async def set_custom_eq_band(self, band: EqBand, *, ensure_custom_preset: bool = True) -> bool:
        try:
            if ensure_custom_preset and self.state.eq_preset != EqPreset.CUSTOMIZED:
                await self.send_frame(cmd_set_eq_preset(EqPreset.CUSTOMIZED), OP_EQ_PRESET_SET)
                self.state.eq_preset = EqPreset.CUSTOMIZED
            await self.send_frame(
                cmd_set_custom_eq_band(band),
                OP_CUSTOM_EQ_SET_BAND,
                expect_reply=True,
                timeout=2.5,
            )
            for idx, existing in enumerate(self.state.custom_eq.bands):
                if existing.index == band.index:
                    self.state.custom_eq.bands[idx] = band.clone()
                    break
            self.state_updated.emit(self.state)
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to update EQ band {band.index}: {exc}")
            return False

    async def set_all_custom_eq_bands(self, bands: list[EqBand]) -> bool:
        try:
            if self.state.eq_preset != EqPreset.CUSTOMIZED:
                await self.send_frame(cmd_set_eq_preset(EqPreset.CUSTOMIZED), OP_EQ_PRESET_SET)
                self.state.eq_preset = EqPreset.CUSTOMIZED
                await asyncio.sleep(0.08)
            for band in bands:
                await self.send_frame(
                    cmd_set_custom_eq_band(band),
                    OP_CUSTOM_EQ_SET_BAND,
                    expect_reply=True,
                    timeout=2.5,
                )
                await asyncio.sleep(0.05)
            await self._safe_query(cmd_get_custom_eq(), 0x43)
            self.status_message.emit("Custom 6-band EQ written to speaker.")
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to apply custom EQ: {exc}")
            return False

    async def set_custom_eq_meta(self, name: str) -> bool:
        try:
            await self.send_frame(cmd_set_custom_eq_meta(name), 0x47, expect_reply=True, timeout=2.5)
            await self._safe_query(cmd_get_custom_eq(), 0x43)
            self.status_message.emit(f"Saved EQ profile label '{name}' to speaker.")
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to save EQ metadata: {exc}")
            return False

    async def refresh_custom_eq(self) -> None:
        await self._safe_query(cmd_get_custom_eq(), 0x43)

    async def set_smart_light(self, timer: SmartLightTimer, sensitivity: SmartLightSensitivity) -> bool:
        try:
            await self.send_frame(
                cmd_set_smart_light(timer, sensitivity),
                OP_SMART_LIGHT_SET,
                expect_reply=True,
            )
            self.status_message.emit(f"Smart light updated ({timer.label}, {sensitivity.label}).")
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to update smart light: {exc}")
            return False

    async def set_prompt_tone(self, enabled: bool) -> bool:
        try:
            await self.send_frame(
                cmd_set_prompt_tone(enabled),
                OP_PROMPT_TONE_SET,
                expect_reply=True,
            )
            self.state.prompt_tone_enabled = enabled
            self.state_updated.emit(self.state)
            await self._safe_query(cmd_get_prompt_tone(), 0x86)
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to update prompt tone: {exc}")
            return False

    async def set_ldac(self, mode: LdacMode) -> bool:
        try:
            # Toggling LDAC in Bluetooth mode can drop BLE/Classic immediately with no ACK.
            await self.send_frame(cmd_set_ldac(mode), OP_LDAC_SET, expect_reply=True, timeout=3.0)
            self.state.ldac_mode = mode
            self.state_updated.emit(self.state)
            await asyncio.sleep(0.3)
            if self.is_connected:
                await self._safe_query(cmd_get_ldac(), 0x48)
                await self._safe_query(cmd_get_audio_decoding(), 0x68)
            self.status_message.emit(f"LDAC preference set to {mode.label}.")
            return True
        except asyncio.TimeoutError:
            self.status_message.emit(
                "LDAC command sent — speaker may have restarted Bluetooth link. Reconnect to verify."
            )
            return True
        except Exception as exc:
            if not self.is_connected:
                self.status_message.emit(
                    "LDAC command sent and Bluetooth link restarted (expected on M60). Reconnect to verify."
                )
                return True
            self.error_occurred.emit(f"Failed to set LDAC mode: {exc}")
            return False

    async def set_device_name(self, name: str) -> bool:
        try:
            frame = cmd_set_name(name)
            await self.send_frame(frame, OP_NAME_SET, expect_reply=True, timeout=3.0)
            await self._safe_query(cmd_get_name(), 0xC9)
            self.status_message.emit(f"Device renamed to '{self.state.device_name or name}'.")
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to rename device: {exc}")
            return False

    async def send_media_action(self, action: MediaAction) -> bool:
        try:
            await self.send_frame(cmd_media_action(action), OP_MEDIA_ACTION, expect_reply=False)
            return True
        except Exception as exc:
            self.error_occurred.emit(f"Failed to send media action: {exc}")
            return False

    async def disconnect_a2dp(self) -> None:
        try:
            await self.send_frame(cmd_disconnect_a2dp(), OP_A2DP_DISCONNECT, expect_reply=False)
            self.status_message.emit("Sent A2DP disconnect command (0xCD).")
        except Exception as exc:
            self.error_occurred.emit(f"A2DP disconnect failed: {exc}")

    async def enter_pairing_mode(self) -> None:
        try:
            await self.send_frame(cmd_pairing_mode(), OP_PAIRING_MODE, expect_reply=False)
            self.status_message.emit("Sent Bluetooth pairing mode command (0xCF).")
        except Exception as exc:
            self.error_occurred.emit(f"Pairing mode command failed: {exc}")

    async def power_off(self) -> None:
        try:
            await self.send_frame(cmd_power_off(), OP_POWER_OFF, expect_reply=False)
            self.status_message.emit("Sent power-off command (0xCE).")
        except Exception as exc:
            self.error_occurred.emit(f"Power-off failed: {exc}")

    async def factory_reset(self) -> None:
        try:
            await self.send_frame(cmd_factory_reset(), OP_FACTORY_RESET, expect_reply=True, timeout=3.0)
            self.status_message.emit("Sent factory reset command (0x07).")
        except asyncio.TimeoutError:
            self.status_message.emit("Factory reset sent (no response — speaker may be resetting).")
        except Exception as exc:
            self.error_occurred.emit(f"Factory reset failed: {exc}")

    async def send_raw_command(self, opcode: int, payload: bytes) -> ParsedFrame | None:
        frame = build_frame(opcode, payload)
        expect = opcode not in NO_ACK_OPCODES
        try:
            return await self.send_frame(frame, opcode, expect_reply=expect, timeout=3.0)
        except asyncio.TimeoutError:
            self.status_message.emit(f"Raw opcode 0x{opcode:02X} sent (no reply within 3 s).")
            return None
        except Exception as exc:
            self.error_occurred.emit(f"Raw command failed: {exc}")
            return None
