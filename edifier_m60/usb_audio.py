"""Native Windows Core Audio (WASAPI) controller for the Edifier M60 USB-C endpoint."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_float, c_uint32, c_void_p, cast, wintypes
from dataclasses import dataclass, field
import math
import subprocess
import sys
from typing import Any

from .protocol import MediaAction, USB_HARDWARE_ID

try:
    import comtypes
    from comtypes import CLSCTX_ALL, CLSCTX_INPROC_SERVER, COMMETHOD, COMError, GUID, HRESULT, IUnknown
    from pycaw.constants import CLSID_MMDeviceEnumerator, STGM
    from pycaw.pycaw import (
        DEVICE_STATE,
        EDataFlow,
        IAudioEndpointVolume,
        IAudioSessionControl2,
        IAudioSessionManager2,
        IMMDeviceEnumerator,
        ISimpleAudioVolume,
    )

    HAS_WASAPI = True
except Exception:
    comtypes = None  # type: ignore[assignment]
    CLSCTX_ALL = 0x17
    CLSCTX_INPROC_SERVER = 0x1
    COMError = OSError  # type: ignore[assignment,misc]
    HAS_WASAPI = False


# Win32 media keys
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

# Audio session states
AUDIO_SESSION_STATE_INACTIVE = 0
AUDIO_SESSION_STATE_ACTIVE = 1
AUDIO_SESSION_STATE_EXPIRED = 2


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
@dataclass
class AudioSessionInfo:
    pid: int
    process_name: str
    display_name: str
    volume_scalar: float
    muted: bool
    is_active: bool


@dataclass
class UsbAudioStatus:
    connected: bool = False
    device_name: str = ""
    device_id: str = ""
    transport: str = ""  # "USB-C", "Bluetooth", or ""
    is_default: bool = False
    volume_scalar: float = 1.0
    volume_db: float = 0.0
    muted: bool = False
    left_scalar: float = 1.0
    right_scalar: float = 1.0
    balance: float = 0.0  # -1.0 (left) .. 0.0 (center) .. +1.0 (right)
    sample_rate: int = 0
    bit_depth: int = 0
    channels: int = 0
    format_label: str = "Unknown"
    is_hires: bool = False
    peak_master: float = 0.0
    peak_left: float = 0.0
    peak_right: float = 0.0
    sessions: list[AudioSessionInfo] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Lightweight COM interfaces for mix format & default endpoint switching
# ---------------------------------------------------------------------------
if HAS_WASAPI:
    class _WAVEFORMATEX(ctypes.Structure):
        _fields_ = [
            ("wFormatTag", wintypes.WORD),
            ("nChannels", wintypes.WORD),
            ("nSamplesPerSec", wintypes.DWORD),
            ("nAvgBytesPerSec", wintypes.DWORD),
            ("nBlockAlign", wintypes.WORD),
            ("wBitsPerSample", wintypes.WORD),
            ("cbSize", wintypes.WORD),
        ]

    class _IAudioMeterInformation(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "pfPeak")),
            COMMETHOD([], HRESULT, "GetMeteringChannelCount", (["out"], POINTER(c_uint32), "pnChannelCount")),
            COMMETHOD(
                [],
                HRESULT,
                "GetChannelsPeakValues",
                (["in"], c_uint32, "u32ChannelCount"),
                (["in"], POINTER(c_float), "afPeakValues"),
            ),
        ]

    class _IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Initialize", (["in"], c_uint32, "ShareMode"), (["in"], c_uint32, "StreamFlags"), (["in"], ctypes.c_longlong, "hnsBufferDuration"), (["in"], ctypes.c_longlong, "hnsPeriodicity"), (["in"], c_void_p, "pFormat"), (["in"], c_void_p, "AudioSessionGuid")),
            COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "pNumBufferFrames")),
            COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(ctypes.c_longlong), "phnsLatency")),
            COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "pNumPaddingFrames")),
            COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], c_uint32, "ShareMode"), (["in"], c_void_p, "pFormat"), (["out"], POINTER(c_void_p), "ppClosestMatch")),
            COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(POINTER(_WAVEFORMATEX)), "ppDeviceFormat")),
        ]

    class _IPolicyConfig(IUnknown):
        _iid_ = GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetMixFormat", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["out"], POINTER(c_void_p), "ppFormat")),
            COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.INT, "bDefault"), (["out"], POINTER(c_void_p), "ppFormat")),
            COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstrDeviceId")),
            COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], c_void_p, "pEndpointFormat"), (["in"], c_void_p, "pMixFormat")),
            COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.INT, "bDefault"), (["out"], c_void_p, "pmftDefaultPeriod"), (["out"], c_void_p, "pmftMinimumPeriod")),
            COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], c_void_p, "pmftPeriod")),
            COMMETHOD([], HRESULT, "GetShareMode", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["out"], c_void_p, "pMode")),
            COMMETHOD([], HRESULT, "SetShareMode", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], c_void_p, "pMode")),
            COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.BOOL, "bFxStore"), (["in"], c_void_p, "key"), (["out"], c_void_p, "pv")),
            COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.BOOL, "bFxStore"), (["in"], c_void_p, "key"), (["in"], c_void_p, "pv")),
            COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.INT, "eRole")),
            COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], wintypes.LPCWSTR, "pwstrDeviceId"), (["in"], wintypes.INT, "bVisible")),
        ]

    _CLSID_POLICY_CONFIG_CLIENT = GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ensure_com() -> None:
    if HAS_WASAPI:
        try:
            comtypes.CoInitialize()
        except Exception:
            pass


def _is_m60_device(dev: Any) -> bool:
    name = (getattr(dev, "FriendlyName", "") or "").upper()
    dev_id = (getattr(dev, "id", "") or "").upper()
    props = getattr(dev, "properties", None) or {}
    if USB_HARDWARE_ID in dev_id:
        return True
    if "EDIFIER M60" in name:
        return True
    for val in props.values():
        s = str(val).upper()
        if USB_HARDWARE_ID in s or "EDIFIER M60" in s:
            return True
    # Fallback match for "M60" only when Edifier is present in properties
    if "M60" in name and any("EDIFIER" in str(v).upper() for v in props.values()):
        return True
    return False


def _get_raw_imm_device(wrapped_dev: Any) -> Any:
    """Handle pycaw differences across versions."""
    return getattr(wrapped_dev, "_dev", wrapped_dev)


def _format_channel_label(channels: int) -> str:
    return {1: "Mono", 2: "Stereo", 4: "Quad", 6: "5.1", 8: "7.1"}.get(channels, f"{channels} ch")


def _compute_balance(left: float, right: float) -> float:
    top = max(left, right)
    if top <= 0.0001:
        return 0.0
    if right >= left:
        return round(1.0 - (left / right), 3)
    return round(-(1.0 - (right / left)), 3)


def _get_process_name_by_pid(pid: int) -> str:
    if pid <= 0 or sys.platform != "win32":
        return "System Sounds"
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return f"PID {pid}"
    try:
        buf_len = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, byref(buf_len)):
            path = buf.value
            name = path.rsplit("\\", 1)[-1]
            if name.lower().endswith(".exe"):
                name = name[:-4]
            return name
        return f"PID {pid}"
    finally:
        kernel32.CloseHandle(handle)


def _parse_wave_format(fmt_ptr: Any) -> tuple[int, int, int]:
    """Return (sample_rate, bit_depth, channels) from WAVEFORMATEX/WAVEFORMATEXTENSIBLE."""
    fmt = fmt_ptr.contents
    sample_rate = int(fmt.nSamplesPerSec)
    channels = int(fmt.nChannels)
    bit_depth = int(fmt.wBitsPerSample)
    # WAVE_FORMAT_EXTENSIBLE (0xFFFE): valid bits stored right after WAVEFORMATEX
    if fmt.wFormatTag == 0xFFFE and fmt.cbSize >= 2:
        addr = ctypes.addressof(fmt) + ctypes.sizeof(_WAVEFORMATEX)
        valid_bits = wintypes.WORD.from_address(addr).value
        if 8 <= valid_bits <= 32:
            bit_depth = int(valid_bits)
    return sample_rate, bit_depth, channels


def send_windows_media_key(action: MediaAction) -> None:
    """Send a native Windows media key event (fallback when speaker is on USB-C)."""
    if sys.platform != "win32":
        return
    vk_map = {
        MediaAction.PLAY: VK_MEDIA_PLAY_PAUSE,
        MediaAction.PAUSE: VK_MEDIA_PLAY_PAUSE,
        MediaAction.NEXT: VK_MEDIA_NEXT_TRACK,
        MediaAction.PREVIOUS: VK_MEDIA_PREV_TRACK,
    }
    vk = vk_map.get(action)
    if vk is None:
        return
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def open_windows_sound_settings() -> None:
    if sys.platform == "win32":
        try:
            subprocess.Popen(["cmd", "/c", "start", "ms-settings:sound"], shell=False)
        except Exception:
            pass


def open_classic_sound_panel() -> None:
    if sys.platform == "win32":
        try:
            subprocess.Popen(["control", "mmsys.cpl", "sounds"], shell=False)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------
def _read_endpoint_metadata(imm_dev: Any) -> tuple[str, str, str]:
    """Read (friendly_name, enumerator_name, instance_id) with minimal COM overhead."""
    friendly_name = ""
    enumerator_name = ""
    instance_id = ""
    try:
        store = imm_dev.OpenPropertyStore(STGM.STGM_READ.value)
        if store is None:
            return "", "", ""
        count = store.GetCount()
        for j in range(count):
            try:
                pk = store.GetAt(j)
                fmt = str(pk).upper()
                want_name = pk.pid == 14 and "A45C254E-DF1C-4EFD-8020-67D146A850E0" in fmt
                want_enum = pk.pid == 24 and "A45C254E-DF1C-4EFD-8020-67D146A850E0" in fmt
                want_inst = pk.pid == 2 and "B3F8FA53-0004-438E-9003-51A46E139BFC" in fmt
                if not (want_name or want_enum or want_inst):
                    continue
                pv = store.GetValue(pk)
                try:
                    val = str(pv.GetValue() or "")
                finally:
                    pv.clear()
                if want_name:
                    friendly_name = val
                elif want_enum:
                    enumerator_name = val
                elif want_inst:
                    instance_id = val
                if friendly_name and enumerator_name and instance_id:
                    break
            except Exception:
                continue
    except Exception:
        pass
    return friendly_name, enumerator_name, instance_id


class UsbAudioController:
    """Controls the Edifier M60 audio endpoint (preferring USB-C over BT) via Windows Core Audio."""

    def __init__(self) -> None:
        self._enumerator: Any = None
        self._cached_id: str = ""
        self._cached_name: str = ""
        self._cached_transport: str = ""
        self._cached_dev: Any = None
        self._cached_vol: Any = None
        self._cached_meter: Any = None
        self._cached_session_mgr: Any = None

    def _clear_cache(self) -> None:
        self._cached_id = ""
        self._cached_name = ""
        self._cached_transport = ""
        self._cached_dev = None
        self._cached_vol = None
        self._cached_meter = None
        self._cached_session_mgr = None

    def _get_enumerator(self) -> Any:
        if self._enumerator is None:
            self._enumerator = comtypes.CoCreateInstance(
                CLSID_MMDeviceEnumerator,
                IMMDeviceEnumerator,
                CLSCTX_INPROC_SERVER,
            )
        return self._enumerator

    def _resolve_device(self, force_refresh: bool = False) -> tuple[Any, str, str, str] | None:
        """Return (imm_device, device_id, friendly_name, transport) or None."""
        if not HAS_WASAPI or sys.platform != "win32":
            return None
        _ensure_com()

        # Fast path: reuse cached USB-C endpoint without re-enumerating.
        # If cached endpoint is Bluetooth, allow re-check so USB-C wins once plugged in.
        if (
            not force_refresh
            and self._cached_dev is not None
            and self._cached_vol is not None
            and self._cached_id
            and self._cached_transport == "USB-C"
        ):
            try:
                if int(self._cached_dev.GetState()) == 1:
                    return self._cached_dev, self._cached_id, self._cached_name, self._cached_transport
            except Exception:
                pass
            self._clear_cache()

        try:
            enumerator = self._get_enumerator()
            collection = enumerator.EnumAudioEndpoints(
                EDataFlow.eRender.value,
                DEVICE_STATE.ACTIVE.value,
            )
            if collection is None:
                self._clear_cache()
                return None
            count = collection.GetCount()
        except Exception:
            self._enumerator = None
            self._clear_cache()
            return None

        best_usb: tuple[Any, str, str, str] | None = None
        best_bt: tuple[Any, str, str, str] | None = None
        for i in range(count):
            try:
                dev = collection.Item(i)
                if dev is None:
                    continue
                dev_id = str(dev.GetId() or "")
                name, enum_name, inst_id = _read_endpoint_metadata(dev)
                id_upper = dev_id.upper()
                name_upper = name.upper()
                enum_upper = enum_name.upper()
                inst_upper = inst_id.upper()

                is_m60_usb = USB_HARDWARE_ID in id_upper or USB_HARDWARE_ID in inst_upper
                is_m60_name = "EDIFIER M60" in name_upper
                if not (is_m60_usb or is_m60_name):
                    continue

                if is_m60_usb or enum_upper == "USB":
                    best_usb = (dev, dev_id, name or "EDIFIER M60", "USB-C")
                    break
                if best_bt is None:
                    transport = "Bluetooth" if "BTH" in enum_upper or "BTHENUM" in inst_upper else "USB-C"
                    best_bt = (dev, dev_id, name or "EDIFIER M60", transport)
            except Exception:
                continue

        chosen = best_usb or best_bt
        if chosen is None:
            self._clear_cache()
            return None

        match_dev, match_id, match_name, match_transport = chosen
        if (
            not force_refresh
            and match_id == self._cached_id
            and self._cached_dev is not None
            and self._cached_vol is not None
        ):
            self._cached_transport = match_transport
            return self._cached_dev, self._cached_id, self._cached_name, self._cached_transport

        self._clear_cache()
        self._cached_id = match_id
        self._cached_name = match_name
        self._cached_transport = match_transport
        self._cached_dev = match_dev
        try:
            iface = match_dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            self._cached_vol = iface.QueryInterface(IAudioEndpointVolume)
        except Exception:
            self._cached_vol = None
        try:
            iface = match_dev.Activate(_IAudioMeterInformation._iid_, CLSCTX_ALL, None)
            self._cached_meter = iface.QueryInterface(_IAudioMeterInformation)
        except Exception:
            self._cached_meter = None
        try:
            iface = match_dev.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
            self._cached_session_mgr = iface.QueryInterface(IAudioSessionManager2)
        except Exception:
            self._cached_session_mgr = None

        return match_dev, match_id, match_name, match_transport

    def _is_default_device(self, device_id: str) -> bool:
        if not HAS_WASAPI or not device_id:
            return False
        try:
            enumerator = self._get_enumerator()
            # eRender = 0, eMultimedia = 1
            default_dev = enumerator.GetDefaultAudioEndpoint(EDataFlow.eRender.value, 1)
            if default_dev is None:
                return False
            return str(default_dev.GetId()).lower() == device_id.lower()
        except Exception:
            return False

    def _read_mix_format(self, raw_dev: Any) -> tuple[int, int, int]:
        if not HAS_WASAPI or raw_dev is None:
            return 0, 0, 0
        try:
            iface = raw_dev.Activate(_IAudioClient._iid_, CLSCTX_ALL, None)
            client = iface.QueryInterface(_IAudioClient)
            fmt_ptr = client.GetMixFormat()
            try:
                return _parse_wave_format(fmt_ptr)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(fmt_ptr)
        except Exception:
            return 0, 0, 0

    def get_peak_levels(self) -> tuple[float, float, float]:
        """Return (master, left, right) peaks in 0.0..1.0."""
        if not HAS_WASAPI or self._cached_meter is None:
            if self._resolve_device() is None or self._cached_meter is None:
                return 0.0, 0.0, 0.0
        try:
            master = float(self._cached_meter.GetPeakValue())
            try:
                ch_count = int(self._cached_meter.GetMeteringChannelCount())
                if ch_count >= 2:
                    arr = (c_float * ch_count)()
                    self._cached_meter.GetChannelsPeakValues(ch_count, arr)
                    return master, float(arr[0]), float(arr[1])
            except Exception:
                pass
            return master, master, master
        except (COMError, Exception):
            self._clear_cache()
            return 0.0, 0.0, 0.0

    def get_sessions(self) -> list[AudioSessionInfo]:
        sessions: list[AudioSessionInfo] = []
        if not HAS_WASAPI:
            return sessions
        if self._cached_session_mgr is None:
            if self._resolve_device() is None or self._cached_session_mgr is None:
                return sessions
        try:
            enumerator = self._cached_session_mgr.GetSessionEnumerator()
            count = enumerator.GetCount()
            for i in range(count):
                try:
                    ctl = enumerator.GetSession(i)
                    ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                    pid = int(ctl2.GetProcessId())
                    state = int(ctl2.GetState())
                    if state == AUDIO_SESSION_STATE_EXPIRED:
                        continue
                    disp = ""
                    try:
                        disp = ctl2.GetDisplayName() or ""
                    except Exception:
                        pass
                    proc = _get_process_name_by_pid(pid)
                    if not disp or disp.startswith("@"):
                        disp = proc
                    sav = ctl.QueryInterface(ISimpleAudioVolume)
                    vol = float(sav.GetMasterVolume())
                    muted = bool(sav.GetMute())
                    sessions.append(
                        AudioSessionInfo(
                            pid=pid,
                            process_name=proc,
                            display_name=disp,
                            volume_scalar=max(0.0, min(1.0, vol)),
                            muted=muted,
                            is_active=(state == AUDIO_SESSION_STATE_ACTIVE),
                        )
                    )
                except Exception:
                    continue
        except (COMError, Exception):
            self._clear_cache()
        sessions.sort(key=lambda s: (not s.is_active, s.display_name.lower()))
        return sessions

    def set_session_volume(self, pid: int, scalar: float) -> bool:
        if not HAS_WASAPI or self._cached_session_mgr is None:
            return False
        target = max(0.0, min(1.0, float(scalar)))
        try:
            enumerator = self._cached_session_mgr.GetSessionEnumerator()
            for i in range(enumerator.GetCount()):
                ctl = enumerator.GetSession(i)
                ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                if int(ctl2.GetProcessId()) == pid:
                    sav = ctl.QueryInterface(ISimpleAudioVolume)
                    sav.SetMasterVolume(target, None)
                    return True
        except Exception:
            pass
        return False

    def set_session_mute(self, pid: int, muted: bool) -> bool:
        if not HAS_WASAPI or self._cached_session_mgr is None:
            return False
        try:
            enumerator = self._cached_session_mgr.GetSessionEnumerator()
            for i in range(enumerator.GetCount()):
                ctl = enumerator.GetSession(i)
                ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                if int(ctl2.GetProcessId()) == pid:
                    sav = ctl.QueryInterface(ISimpleAudioVolume)
                    sav.SetMute(1 if muted else 0, None)
                    return True
        except Exception:
            pass
        return False

    def get_status(self, include_sessions: bool = False) -> UsbAudioStatus:
        resolved = self._resolve_device()
        if resolved is None:
            return UsbAudioStatus(connected=False)

        _, dev_id, name, transport = resolved
        status = UsbAudioStatus(
            connected=True,
            device_name=name,
            device_id=dev_id,
            transport=transport,
            is_default=self._is_default_device(dev_id),
        )

        if self._cached_vol is not None:
            try:
                status.volume_scalar = max(0.0, min(1.0, float(self._cached_vol.GetMasterVolumeLevelScalar())))
                status.volume_db = float(self._cached_vol.GetMasterVolumeLevel())
                status.muted = bool(self._cached_vol.GetMute())
                ch_count = int(self._cached_vol.GetChannelCount())
                if ch_count >= 2:
                    left = float(self._cached_vol.GetChannelVolumeLevelScalar(0))
                    right = float(self._cached_vol.GetChannelVolumeLevelScalar(1))
                    status.left_scalar = max(0.0, min(1.0, left))
                    status.right_scalar = max(0.0, min(1.0, right))
                    status.balance = _compute_balance(status.left_scalar, status.right_scalar)
            except (COMError, Exception):
                self._clear_cache()
                return UsbAudioStatus(connected=False)

        sr, bd, ch = self._read_mix_format(self._cached_dev)
        status.sample_rate = sr
        status.bit_depth = bd
        status.channels = ch
        if sr > 0:
            sr_khz = sr / 1000.0
            sr_text = f"{sr_khz:g} kHz"
            bd_text = f"{bd}-bit / " if bd > 0 else ""
            status.format_label = f"{bd_text}{sr_text} {_format_channel_label(ch)}"
            status.is_hires = sr >= 88200 or bd >= 24
        else:
            status.format_label = "USB Audio (Active)"

        pm, pl, pr = self.get_peak_levels()
        status.peak_master = pm
        status.peak_left = pl
        status.peak_right = pr

        if include_sessions:
            status.sessions = self.get_sessions()

        return status

    def set_volume(self, scalar: float) -> bool:
        if self._cached_vol is None and self._resolve_device() is None:
            return False
        if self._cached_vol is None:
            return False
        target = max(0.0, min(1.0, float(scalar)))
        try:
            self._cached_vol.SetMasterVolumeLevelScalar(target, None)
            return True
        except (COMError, Exception):
            self._clear_cache()
            return False

    def set_mute(self, muted: bool) -> bool:
        if self._cached_vol is None and self._resolve_device() is None:
            return False
        if self._cached_vol is None:
            return False
        try:
            self._cached_vol.SetMute(1 if muted else 0, None)
            return True
        except (COMError, Exception):
            self._clear_cache()
            return False

    def set_channel_volumes(self, left: float, right: float) -> bool:
        if self._cached_vol is None and self._resolve_device() is None:
            return False
        if self._cached_vol is None:
            return False
        try:
            ch_count = int(self._cached_vol.GetChannelCount())
            if ch_count < 2:
                return False
            self._cached_vol.SetChannelVolumeLevelScalar(0, max(0.0, min(1.0, left)), None)
            self._cached_vol.SetChannelVolumeLevelScalar(1, max(0.0, min(1.0, right)), None)
            return True
        except (COMError, Exception):
            self._clear_cache()
            return False

    def set_balance(self, balance: float) -> bool:
        """Set stereo balance (-1.0 full left, 0.0 center, +1.0 full right)."""
        if self._cached_vol is None and self._resolve_device() is None:
            return False
        if self._cached_vol is None:
            return False
        bal = max(-1.0, min(1.0, float(balance)))
        try:
            master = max(0.0, min(1.0, float(self._cached_vol.GetMasterVolumeLevelScalar())))
            base = master if master > 0.001 else 1.0
            if bal <= 0.0:
                left = base
                right = base * (1.0 + bal)
            else:
                left = base * (1.0 - bal)
                right = base
            return self.set_channel_volumes(left, right)
        except (COMError, Exception):
            self._clear_cache()
            return False

    def set_as_default(self) -> bool:
        resolved = self._resolve_device()
        if resolved is None or not HAS_WASAPI:
            return False
        _, device_id, _, _ = resolved
        try:
            policy = comtypes.CoCreateInstance(
                _CLSID_POLICY_CONFIG_CLIENT,
                interface=_IPolicyConfig,
                clsctx=CLSCTX_ALL,
            )
            # eConsole = 0, eMultimedia = 1, eCommunications = 2
            for role in (0, 1, 2):
                policy.SetDefaultEndpoint(device_id, role)
            return True
        except Exception:
            return False


def scalar_to_percent(scalar: float) -> int:
    return int(round(max(0.0, min(1.0, scalar)) * 100))


def percent_to_scalar(percent: int) -> float:
    return max(0.0, min(1.0, percent / 100.0))


def linear_to_dbfs(value: float) -> float:
    if value <= 0.00001:
        return -96.0
    return max(-96.0, 20.0 * math.log10(value))
