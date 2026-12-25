"""Pure, zero-I/O protocol implementation for the Edifier M60 BLE control interface.

All opcodes, frame structures, checksum rules, and payload decoders match the
community-verified Edifier M60 ConneX BLE protocol reference (firmware 2.4.1+).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
import struct
import time
from typing import Iterable

# ---------------------------------------------------------------------------
# Hardware & BLE GATT identifiers
# ---------------------------------------------------------------------------
USB_VID = 0x2D99
USB_PID = 0xA094
USB_HARDWARE_ID = "VID_2D99&PID_A094"

ADV_SERVICE_UUID = "0000f600-0000-1000-8000-00805f9b34fb"
GATT_SERVICE_UUID = "4809f601-1a48-11e9-ab14-d663bd873d93"
CHAR_NOTIFY_UUID = "48090001-1a48-11e9-ab14-d663bd873d93"
CHAR_WRITE_UUID = "48090002-1a48-11e9-ab14-d663bd873d93"

M60_INPUT_GROUP = 0x0F
M60_MAX_VOLUME = 16
MAX_DEVICE_NAME_BYTES = 35

DEFAULT_EQ_BAND_FREQS: tuple[int, ...] = (62, 250, 1000, 4000, 8000, 16000)
CUSTOM_EQ_FORMAT_M60 = 0x03
CUSTOM_EQ_BAND_COUNT = 6
CUSTOM_EQ_GAIN_MIN = 0   # -3.0 dB
CUSTOM_EQ_GAIN_ZERO = 6  #  0.0 dB
CUSTOM_EQ_GAIN_MAX = 12  # +3.0 dB
CUSTOM_EQ_DEFAULT_Q = 0x07

PROMPT_TONE_INDEX_BT = 0x02
PROMPT_TONE_TYPE_STANDARD = 0x01
SMART_LIGHT_INDEX = 0x03

# Frame headers
HEADER_TX = (0xAA, 0xEC)
HEADER_RX = (0xBB, 0xEC)
HEADER_ACK_ALT = (0xCC, 0xEC)
VALID_RX_HEADERS = {HEADER_RX, HEADER_ACK_ALT, HEADER_TX}

# ---------------------------------------------------------------------------
# Opcodes
# ---------------------------------------------------------------------------
OP_FACTORY_RESET = 0x07
OP_CUSTOM_EQ_GET = 0x43
OP_CUSTOM_EQ_SET_BAND = 0x44
OP_CUSTOM_EQ_SET_FULL = 0x46
OP_CUSTOM_EQ_SET_META = 0x47
OP_LDAC_GET = 0x48
OP_LDAC_SET = 0x49
OP_INPUT_GET = 0x61
OP_INPUT_SET = 0x62
OP_VOLUME_GET = 0x66
OP_VOLUME_SET = 0x67
OP_AUDIO_DECODING_GET = 0x68
OP_SMART_LIGHT_GET = 0x84
OP_SMART_LIGHT_SET = 0x85
OP_PROMPT_TONE_GET = 0x86
OP_PROMPT_TONE_SET = 0x87
OP_MEDIA_ACTION = 0xC2
OP_A2DP_STATE_GET = 0xC3
OP_EQ_PRESET_SET = 0xC4
OP_FIRMWARE_GET = 0xC6
OP_CLASSIC_ADDR_GET = 0xC8
OP_NAME_GET = 0xC9
OP_NAME_SET = 0xCA
OP_A2DP_DISCONNECT = 0xCD
OP_POWER_OFF = 0xCE
OP_PAIRING_MODE = 0xCF
OP_EQ_PRESET_GET = 0xD5
OP_CAPABILITIES_GET = 0xD8

OPCODE_NAMES: dict[int, str] = {
    OP_FACTORY_RESET: "Factory Reset",
    OP_CUSTOM_EQ_GET: "Custom EQ Get",
    OP_CUSTOM_EQ_SET_BAND: "Custom EQ Set Band",
    OP_CUSTOM_EQ_SET_FULL: "Custom EQ Set Full",
    OP_CUSTOM_EQ_SET_META: "Custom EQ Set Meta",
    OP_LDAC_GET: "LDAC Get",
    OP_LDAC_SET: "LDAC Set",
    OP_INPUT_GET: "Input Get",
    OP_INPUT_SET: "Input Set",
    OP_VOLUME_GET: "Volume Get",
    OP_VOLUME_SET: "Volume Set",
    OP_AUDIO_DECODING_GET: "Audio Decoding Get",
    OP_SMART_LIGHT_GET: "Smart Light Get",
    OP_SMART_LIGHT_SET: "Smart Light Set",
    OP_PROMPT_TONE_GET: "Prompt Tone Get",
    OP_PROMPT_TONE_SET: "Prompt Tone Set",
    OP_MEDIA_ACTION: "Media Action",
    OP_A2DP_STATE_GET: "A2DP State Get",
    OP_EQ_PRESET_SET: "EQ Preset Set",
    OP_FIRMWARE_GET: "Firmware Get",
    OP_CLASSIC_ADDR_GET: "Classic BT Addr Get",
    OP_NAME_GET: "Device Name Get",
    OP_NAME_SET: "Device Name Set",
    OP_A2DP_DISCONNECT: "A2DP Disconnect",
    OP_POWER_OFF: "Power Off",
    OP_PAIRING_MODE: "Pairing Mode",
    OP_EQ_PRESET_GET: "EQ Preset Get",
    OP_CAPABILITIES_GET: "Capabilities Get",
}

NO_ACK_OPCODES: frozenset[int] = frozenset(
    {
        OP_MEDIA_ACTION,
        OP_A2DP_DISCONNECT,
        OP_POWER_OFF,
        OP_PAIRING_MODE,
    }
)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class InputSource(IntEnum):
    BLUETOOTH = 0x01
    USB = 0x02
    AUX = 0x03

    @property
    def label(self) -> str:
        return {
            InputSource.BLUETOOTH: "Bluetooth",
            InputSource.USB: "USB-C",
            InputSource.AUX: "AUX",
        }[self]

    @property
    def led_color(self) -> str:
        return {
            InputSource.BLUETOOTH: "#3B82F6",  # Blue LED on M60
            InputSource.USB: "#EF4444",        # Red LED on M60
            InputSource.AUX: "#10B981",        # Green LED on M60
        }[self]


class EqPreset(IntEnum):
    MUSIC = 0x00
    MONITOR = 0x01
    GAME = 0x02
    MOVIE = 0x03
    CUSTOMIZED = 0x04

    @property
    def label(self) -> str:
        return {
            EqPreset.MUSIC: "Music",
            EqPreset.MONITOR: "Monitor",
            EqPreset.GAME: "Game",
            EqPreset.MOVIE: "Movie",
            EqPreset.CUSTOMIZED: "Customized",
        }[self]


class SmartLightTimer(IntEnum):
    SEC_5 = 0x00
    SEC_10 = 0x01
    SEC_20 = 0x02
    ALWAYS_ON = 0x03

    @property
    def label(self) -> str:
        return {
            SmartLightTimer.SEC_5: "5 s",
            SmartLightTimer.SEC_10: "10 s",
            SmartLightTimer.SEC_20: "20 s",
            SmartLightTimer.ALWAYS_ON: "Always On",
        }[self]


class SmartLightSensitivity(IntEnum):
    HIGH = 0x00
    GENERAL = 0x01
    LOW = 0x02

    @property
    def label(self) -> str:
        return {
            SmartLightSensitivity.HIGH: "High",
            SmartLightSensitivity.GENERAL: "General",
            SmartLightSensitivity.LOW: "Low",
        }[self]


class LdacMode(IntEnum):
    OFF = 0x00
    KHZ_48 = 0x01
    KHZ_96 = 0x02

    @property
    def label(self) -> str:
        return {
            LdacMode.OFF: "Disabled (SBC/AAC)",
            LdacMode.KHZ_48: "44.1 / 48 kHz",
            LdacMode.KHZ_96: "96 kHz",
        }[self]


class MediaAction(IntEnum):
    PLAY = 0x00
    PAUSE = 0x01
    NEXT = 0x04
    PREVIOUS = 0x05

    @property
    def label(self) -> str:
        return {
            MediaAction.PLAY: "Play",
            MediaAction.PAUSE: "Pause",
            MediaAction.NEXT: "Next",
            MediaAction.PREVIOUS: "Previous",
        }[self]


class AudioDecodingStatus(IntEnum):
    STANDARD = 0x00
    WIRELESS_HIRES = 0x04
    WIRED_HIRES = 0x05
    KHZ_192 = 0x09

    @property
    def label(self) -> str:
        return {
            AudioDecodingStatus.STANDARD: "Standard",
            AudioDecodingStatus.WIRELESS_HIRES: "Hi-Res Wireless (LDAC)",
            AudioDecodingStatus.WIRED_HIRES: "Hi-Res Wired (96 kHz / AUX)",
            AudioDecodingStatus.KHZ_192: "192 kHz Hi-Res",
        }[self]

    @property
    def is_hires(self) -> bool:
        return self in (
            AudioDecodingStatus.WIRELESS_HIRES,
            AudioDecodingStatus.WIRED_HIRES,
            AudioDecodingStatus.KHZ_192,
        )


class A2dpState(IntEnum):
    CLOSED = 0x03
    ACTIVE = 0x0D

    @property
    def label(self) -> str:
        return {
            A2dpState.CLOSED: "Closed",
            A2dpState.ACTIVE: "Active / Streaming",
        }[self]


# ---------------------------------------------------------------------------
# Helpers & Dataclasses
# ---------------------------------------------------------------------------
def compute_checksum(data: bytes | bytearray) -> int:
    """Return the low 8 bits of the sum of all bytes."""
    return sum(data) & 0xFF


def format_hex(data: bytes | bytearray) -> str:
    return " ".join(f"{b:02X}" for b in data)


def gain_code_to_db(code: int) -> float:
    return (code - CUSTOM_EQ_GAIN_ZERO) * 0.5


def gain_db_to_code(db: float) -> int:
    rounded = round(db * 2.0) / 2.0
    code = int(round(rounded / 0.5 + CUSTOM_EQ_GAIN_ZERO))
    return max(CUSTOM_EQ_GAIN_MIN, min(CUSTOM_EQ_GAIN_MAX, code))


def format_freq_label(freq_hz: int) -> str:
    if freq_hz >= 1000:
        val = freq_hz / 1000.0
        return f"{val:g} kHz"
    return f"{freq_hz} Hz"


@dataclass(frozen=True)
class ParsedFrame:
    header: tuple[int, int]
    opcode: int
    payload: bytes
    raw: bytes

    @property
    def checksum_ok(self) -> bool:
        return len(self.raw) >= 6 and compute_checksum(self.raw[:-1]) == self.raw[-1]

    @property
    def opcode_name(self) -> str:
        return OPCODE_NAMES.get(self.opcode, f"Unknown (0x{self.opcode:02X})")

    @property
    def is_alt_ack(self) -> bool:
        return self.header == HEADER_ACK_ALT


@dataclass
class EqBand:
    index: int
    filter_type: int = 0x00
    freq_hz: int = 1000
    gain_code: int = CUSTOM_EQ_GAIN_ZERO
    q_val: int = CUSTOM_EQ_DEFAULT_Q

    @property
    def gain_db(self) -> float:
        return gain_code_to_db(self.gain_code)

    @gain_db.setter
    def gain_db(self, db: float) -> None:
        self.gain_code = gain_db_to_code(db)

    def to_bytes(self) -> bytes:
        gain = max(CUSTOM_EQ_GAIN_MIN, min(CUSTOM_EQ_GAIN_MAX, int(self.gain_code)))
        freq = max(20, min(20000, int(self.freq_hz)))
        return struct.pack(
            ">BBHBB",
            int(self.index) & 0xFF,
            int(self.filter_type) & 0xFF,
            freq,
            gain & 0xFF,
            int(self.q_val) & 0xFF,
        )

    @classmethod
    def from_bytes(cls, data: bytes) -> "EqBand":
        if len(data) != 6:
            raise ValueError(f"EQ band record must be 6 bytes, got {len(data)}")
        index, filter_type, freq_hz, gain_code, q_val = struct.unpack(">BBHBB", data)
        return cls(
            index=index,
            filter_type=filter_type,
            freq_hz=freq_hz,
            gain_code=gain_code,
            q_val=q_val,
        )

    def clone(self) -> "EqBand":
        return EqBand(
            index=self.index,
            filter_type=self.filter_type,
            freq_hz=self.freq_hz,
            gain_code=self.gain_code,
            q_val=self.q_val,
        )


def default_eq_bands(gains_db: Iterable[float] | None = None) -> list[EqBand]:
    if gains_db is None:
        gain_list = [0.0] * CUSTOM_EQ_BAND_COUNT
    else:
        gain_list = list(gains_db)
        if len(gain_list) != CUSTOM_EQ_BAND_COUNT:
            raise ValueError(f"Expected {CUSTOM_EQ_BAND_COUNT} gains, got {len(gain_list)}")
    return [
        EqBand(
            index=i,
            filter_type=0x00,
            freq_hz=DEFAULT_EQ_BAND_FREQS[i],
            gain_code=gain_db_to_code(gain_list[i]),
            q_val=CUSTOM_EQ_DEFAULT_Q,
        )
        for i in range(CUSTOM_EQ_BAND_COUNT)
    ]


@dataclass
class CustomEqState:
    format_id: int = CUSTOM_EQ_FORMAT_M60
    bands: list[EqBand] = field(default_factory=default_eq_bands)
    timestamp: int | None = None
    name: str = ""

    def clone(self) -> "CustomEqState":
        return CustomEqState(
            format_id=self.format_id,
            bands=[b.clone() for b in self.bands],
            timestamp=self.timestamp,
            name=self.name,
        )


@dataclass
class SmartLightState:
    timer: SmartLightTimer = SmartLightTimer.SEC_10
    sensitivity: SmartLightSensitivity = SmartLightSensitivity.GENERAL


@dataclass
class CapabilitiesInfo:
    raw: bytes
    has_battery: bool = False
    supports_name_rw: bool = False
    supports_addr_read: bool = False
    supports_fw_read: bool = False
    max_name_bytes: int = MAX_DEVICE_NAME_BYTES
    supports_a2dp_disconnect: bool = False
    supports_timed_shutdown: bool = False
    supports_no_audio_shutdown: bool = False
    supports_device_off: bool = False
    ble_ota_flags: int = 0
    eq_profile_id: int = 0
    supports_reset: bool = False
    supports_ldac: bool = False
    supports_source_volume: bool = False
    supports_hires_status: bool = False
    supports_smart_light_prompt: bool = False

    def as_flag_rows(self) -> list[tuple[str, bool, str]]:
        return [
            ("Battery Display", self.has_battery, "Mains-powered desktop monitor"),
            ("Rename Device (0xCA)", self.supports_name_rw, f"Up to {self.max_name_bytes} UTF-8 bytes"),
            ("Classic BT Address (0xC8)", self.supports_addr_read, "Read Classic audio MAC"),
            ("Firmware Version (0xC6)", self.supports_fw_read, "Read firmware triplet"),
            ("A2DP Disconnect (0xCD)", self.supports_a2dp_disconnect, "Disconnect audio stream"),
            ("Timed Shutdown", self.supports_timed_shutdown, "Not supported on M60"),
            ("No-Audio Auto-Off", self.supports_no_audio_shutdown, "Not supported on M60"),
            ("Remote Power Off (0xCE)", self.supports_device_off, "Turn off speaker over BLE"),
            ("Factory Reset (0x07)", self.supports_reset, "Reset speaker settings"),
            ("LDAC Codec (0x48/0x49)", self.supports_ldac, "44.1/48/96 kHz preference"),
            ("Source & Volume Control", self.supports_source_volume, "BT / USB-C / AUX & 0–16 vol"),
            ("Hi-Res Decoding Status (0x68)", self.supports_hires_status, "Wired & wireless status"),
            ("Smart Light & Prompt Tone", self.supports_smart_light_prompt, "0x84/0x85 & 0x86/0x87"),
        ]


@dataclass
class DeviceState:
    connected: bool = False
    ble_address: str = ""
    device_name: str = ""
    firmware_version: str = ""
    classic_bt_addr: str = ""
    input_source: InputSource | None = None
    volume: int | None = None
    max_volume: int = M60_MAX_VOLUME
    eq_preset: EqPreset | None = None
    custom_eq: CustomEqState = field(default_factory=CustomEqState)
    ldac_mode: LdacMode | None = None
    prompt_tone_enabled: bool | None = None
    smart_light: SmartLightState | None = None
    audio_decoding: AudioDecodingStatus | None = None
    audio_decoding_raw: int | None = None
    a2dp_state: A2dpState | None = None
    a2dp_state_raw: int | None = None
    capabilities: CapabilitiesInfo | None = None


# ---------------------------------------------------------------------------
# Frame construction & stream reassembly
# ---------------------------------------------------------------------------
def build_frame(opcode: int, payload: bytes = b"") -> bytes:
    """Build a host-to-speaker frame: AA EC opcode len_hi len_lo payload checksum."""
    if not (0 <= opcode <= 0xFF):
        raise ValueError(f"Opcode out of range: {opcode}")
    length = len(payload)
    if length > 0xFFFF:
        raise ValueError(f"Payload too large: {length}")
    body = bytes((HEADER_TX[0], HEADER_TX[1], opcode, (length >> 8) & 0xFF, length & 0xFF)) + bytes(payload)
    return body + bytes((compute_checksum(body),))


def parse_frame(raw: bytes) -> ParsedFrame:
    """Parse and validate a single complete frame."""
    if len(raw) < 6:
        raise ValueError(f"Frame too short ({len(raw)} bytes)")
    header = (raw[0], raw[1])
    if header not in VALID_RX_HEADERS:
        raise ValueError(f"Invalid header: {raw[0]:02X} {raw[1]:02X}")
    opcode = raw[2]
    length = (raw[3] << 8) | raw[4]
    expected_len = 5 + length + 1
    if len(raw) != expected_len:
        raise ValueError(f"Frame length mismatch: expected {expected_len}, got {len(raw)}")
    expected_cs = compute_checksum(raw[:-1])
    if raw[-1] != expected_cs:
        raise ValueError(f"Checksum mismatch: expected 0x{expected_cs:02X}, got 0x{raw[-1]:02X}")
    payload = bytes(raw[5:-1])
    return ParsedFrame(header=header, opcode=opcode, payload=payload, raw=bytes(raw))


class FrameBuffer:
    """Reassembles fragmented or concatenated BLE notifications into validated frames."""

    def __init__(self, max_buffer_size: int = 4096) -> None:
        self._buf = bytearray()
        self._max_buffer_size = max_buffer_size
        self.dropped_bytes = 0
        self.checksum_errors = 0

    def feed(self, chunk: bytes | bytearray) -> list[ParsedFrame]:
        self._buf.extend(chunk)
        if len(self._buf) > self._max_buffer_size:
            overflow = len(self._buf) - self._max_buffer_size
            del self._buf[:overflow]
            self.dropped_bytes += overflow

        frames: list[ParsedFrame] = []
        while len(self._buf) >= 2:
            header = (self._buf[0], self._buf[1])
            if header not in VALID_RX_HEADERS:
                del self._buf[0]
                self.dropped_bytes += 1
                continue
            if len(self._buf) < 6:
                break
            length = (self._buf[3] << 8) | self._buf[4]
            total_len = 5 + length + 1
            if total_len > 1024:
                # Implausible frame length; advance past false header match.
                del self._buf[0]
                self.dropped_bytes += 1
                continue
            if len(self._buf) < total_len:
                break
            candidate = bytes(self._buf[:total_len])
            expected_cs = compute_checksum(candidate[:-1])
            if candidate[-1] != expected_cs:
                self.checksum_errors += 1
                del self._buf[0]
                self.dropped_bytes += 1
                continue
            del self._buf[:total_len]
            frames.append(
                ParsedFrame(
                    header=header,
                    opcode=candidate[2],
                    payload=candidate[5:-1],
                    raw=candidate,
                )
            )
        return frames

    def clear(self) -> None:
        self._buf.clear()


# ---------------------------------------------------------------------------
# Command encoders
# ---------------------------------------------------------------------------
def cmd_get_capabilities() -> bytes:
    return build_frame(OP_CAPABILITIES_GET)


def cmd_get_name() -> bytes:
    return build_frame(OP_NAME_GET)


def cmd_set_name(name: str) -> bytes:
    encoded = name.encode("utf-8")
    if not encoded:
        raise ValueError("Device name cannot be empty.")
    if len(encoded) > MAX_DEVICE_NAME_BYTES:
        raise ValueError(
            f"Device name must be at most {MAX_DEVICE_NAME_BYTES} UTF-8 bytes (got {len(encoded)})."
        )
    return build_frame(OP_NAME_SET, encoded)


def cmd_get_firmware() -> bytes:
    return build_frame(OP_FIRMWARE_GET)


def cmd_get_classic_addr() -> bytes:
    return build_frame(OP_CLASSIC_ADDR_GET)


def cmd_get_input() -> bytes:
    return build_frame(OP_INPUT_GET)


def cmd_set_input(source: InputSource) -> bytes:
    return build_frame(OP_INPUT_SET, bytes((M60_INPUT_GROUP, int(source))))


def cmd_get_volume() -> bytes:
    return build_frame(OP_VOLUME_GET)


def cmd_set_volume(volume: int, max_volume: int = M60_MAX_VOLUME) -> bytes:
    clamped = max(0, min(max_volume, int(volume)))
    return build_frame(OP_VOLUME_SET, bytes((clamped,)))


def cmd_media_action(action: MediaAction) -> bytes:
    return build_frame(OP_MEDIA_ACTION, bytes((int(action),)))


def cmd_get_eq_preset() -> bytes:
    return build_frame(OP_EQ_PRESET_GET)


def cmd_set_eq_preset(preset: EqPreset) -> bytes:
    return build_frame(OP_EQ_PRESET_SET, bytes((int(preset),)))


def cmd_get_custom_eq() -> bytes:
    return build_frame(OP_CUSTOM_EQ_GET)


def cmd_set_custom_eq_band(band: EqBand) -> bytes:
    return build_frame(OP_CUSTOM_EQ_SET_BAND, band.to_bytes())


def cmd_set_custom_eq_meta(name: str = "", timestamp: int | None = None) -> bytes:
    ts = int(time.time()) if timestamp is None else int(timestamp)
    payload = struct.pack("<I", ts & 0xFFFFFFFF) + name.encode("utf-8")
    return build_frame(OP_CUSTOM_EQ_SET_META, payload)


def cmd_get_ldac() -> bytes:
    return build_frame(OP_LDAC_GET)


def cmd_set_ldac(mode: LdacMode) -> bytes:
    return build_frame(OP_LDAC_SET, bytes((int(mode),)))


def cmd_get_prompt_tone() -> bytes:
    return build_frame(OP_PROMPT_TONE_GET)


def cmd_set_prompt_tone(enabled: bool) -> bytes:
    state_byte = 0x01 if enabled else 0x00
    return build_frame(
        OP_PROMPT_TONE_SET,
        bytes((PROMPT_TONE_INDEX_BT, PROMPT_TONE_TYPE_STANDARD, state_byte)),
    )


def cmd_get_smart_light() -> bytes:
    return build_frame(OP_SMART_LIGHT_GET)


def cmd_set_smart_light(timer: SmartLightTimer, sensitivity: SmartLightSensitivity) -> bytes:
    return build_frame(OP_SMART_LIGHT_SET, bytes((SMART_LIGHT_INDEX, int(timer), int(sensitivity))))


def cmd_get_audio_decoding() -> bytes:
    return build_frame(OP_AUDIO_DECODING_GET)


def cmd_get_a2dp_state() -> bytes:
    return build_frame(OP_A2DP_STATE_GET)


def cmd_disconnect_a2dp() -> bytes:
    return build_frame(OP_A2DP_DISCONNECT)


def cmd_power_off() -> bytes:
    return build_frame(OP_POWER_OFF)


def cmd_pairing_mode() -> bytes:
    return build_frame(OP_PAIRING_MODE)


def cmd_factory_reset() -> bytes:
    return build_frame(OP_FACTORY_RESET)


# ---------------------------------------------------------------------------
# Response decoders
# ---------------------------------------------------------------------------
def decode_capabilities(payload: bytes) -> CapabilitiesInfo:
    if len(payload) < 22:
        raise ValueError(f"Capabilities payload too short: {len(payload)} bytes")
    # Offsets follow the protocol doc (b1..b21, 0-based index matches bN).
    return CapabilitiesInfo(
        raw=bytes(payload),
        has_battery=payload[1] != 0,
        supports_name_rw=payload[2] != 0,
        supports_addr_read=payload[3] != 0,
        supports_fw_read=payload[5] != 0,
        max_name_bytes=MAX_DEVICE_NAME_BYTES,
        supports_a2dp_disconnect=payload[6] != 0,
        supports_timed_shutdown=payload[8] != 0,
        supports_no_audio_shutdown=payload[9] != 0,
        supports_device_off=payload[10] != 0,
        ble_ota_flags=payload[12],
        eq_profile_id=payload[13],
        supports_reset=(payload[17] & 0x20) != 0,
        supports_ldac=(payload[18] & 0x04) != 0,
        supports_source_volume=payload[19] != 0,
        supports_hires_status=payload[20] != 0,
        supports_smart_light_prompt=payload[21] != 0,
    )


def decode_name(payload: bytes) -> str:
    return payload.decode("utf-8", errors="replace")


def decode_firmware(payload: bytes) -> str:
    if len(payload) < 3:
        raise ValueError(f"Firmware payload too short: {len(payload)} bytes")
    return f"{payload[0]}.{payload[1]}.{payload[2]}"


def decode_classic_addr(payload: bytes) -> str:
    if len(payload) != 6:
        raise ValueError(f"Classic BT address payload must be 6 bytes, got {len(payload)}")
    return ":".join(f"{b:02X}" for b in payload)


def decode_input(payload: bytes) -> InputSource:
    if len(payload) < 2:
        raise ValueError(f"Input payload too short: {len(payload)} bytes")
    # Byte 0 is group (0x0F for M60), byte 1 is source value.
    return InputSource(payload[1])


def decode_volume(payload: bytes) -> tuple[int, int]:
    """Return (max_volume, current_volume)."""
    if len(payload) < 2:
        raise ValueError(f"Volume payload too short: {len(payload)} bytes")
    return int(payload[0]), int(payload[1])


def decode_eq_preset(payload: bytes) -> EqPreset:
    if len(payload) < 1:
        raise ValueError("EQ preset payload is empty")
    return EqPreset(payload[0])


def decode_custom_eq(payload: bytes) -> CustomEqState:
    if len(payload) < 2:
        raise ValueError(f"Custom EQ payload too short: {len(payload)} bytes")
    format_id = payload[0]
    band_count = payload[1]
    expected_bands_end = 2 + band_count * 6
    if len(payload) < expected_bands_end:
        raise ValueError(
            f"Custom EQ payload truncated: expected at least {expected_bands_end} bytes, got {len(payload)}"
        )
    bands = [
        EqBand.from_bytes(payload[2 + i * 6 : 2 + (i + 1) * 6])
        for i in range(band_count)
    ]
    suffix = payload[expected_bands_end:]
    timestamp: int | None = None
    name = ""
    if len(suffix) >= 4:
        timestamp = struct.unpack("<I", suffix[:4])[0]
        if len(suffix) > 4:
            name = suffix[4:].decode("utf-8", errors="replace").rstrip("\x00")
    return CustomEqState(format_id=format_id, bands=bands, timestamp=timestamp, name=name)


def decode_ldac(payload: bytes) -> LdacMode:
    if len(payload) < 1:
        raise ValueError("LDAC payload is empty")
    return LdacMode(payload[0])


def decode_prompt_tone(payload: bytes) -> bool:
    if len(payload) < 2:
        raise ValueError(f"Prompt tone payload too short: {len(payload)} bytes")
    return payload[1] != 0


def decode_smart_light(payload: bytes) -> SmartLightState:
    if len(payload) < 3:
        raise ValueError(f"Smart light payload too short: {len(payload)} bytes")
    return SmartLightState(
        timer=SmartLightTimer(payload[1]),
        sensitivity=SmartLightSensitivity(payload[2]),
    )


def decode_audio_decoding(payload: bytes) -> tuple[AudioDecodingStatus | None, int]:
    if len(payload) < 1:
        raise ValueError("Audio decoding payload is empty")
    raw_val = payload[0]
    try:
        return AudioDecodingStatus(raw_val), raw_val
    except ValueError:
        return None, raw_val


def decode_a2dp_state(payload: bytes) -> tuple[A2dpState | None, int]:
    if len(payload) < 1:
        raise ValueError("A2DP state payload is empty")
    raw_val = payload[0]
    try:
        return A2dpState(raw_val), raw_val
    except ValueError:
        return None, raw_val


def apply_frame_to_state(frame: ParsedFrame, state: DeviceState) -> str:
    """Apply a received frame to ``state`` in-place and return a human-readable summary."""
    op = frame.opcode
    p = frame.payload

    try:
        if op == OP_CAPABILITIES_GET and len(p) >= 22:
            state.capabilities = decode_capabilities(p)
            return f"Capabilities (EQ profile {state.capabilities.eq_profile_id})"
        if op == OP_NAME_GET and len(p) >= 1:
            state.device_name = decode_name(p)
            return f"Name = '{state.device_name}'"
        if op == OP_NAME_SET:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"Rename ACK: {'OK' if ok else format_hex(p)}"
        if op == OP_FIRMWARE_GET and len(p) >= 3:
            state.firmware_version = decode_firmware(p)
            return f"Firmware = v{state.firmware_version}"
        if op == OP_CLASSIC_ADDR_GET and len(p) == 6:
            state.classic_bt_addr = decode_classic_addr(p)
            return f"Classic BT MAC = {state.classic_bt_addr}"
        if op == OP_INPUT_GET and len(p) >= 2:
            state.input_source = decode_input(p)
            return f"Input = {state.input_source.label}"
        if op == OP_INPUT_SET:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"Input Set ACK: {'OK' if ok else format_hex(p)}"
        if op in (OP_VOLUME_GET, OP_VOLUME_SET) and len(p) >= 2:
            max_vol, cur_vol = decode_volume(p)
            state.max_volume = max_vol
            state.volume = cur_vol
            tag = "Volume" if op == OP_VOLUME_GET else "Volume ACK"
            return f"{tag} = {cur_vol}/{max_vol}"
        if op == OP_EQ_PRESET_GET and len(p) >= 1:
            state.eq_preset = decode_eq_preset(p)
            return f"EQ Preset = {state.eq_preset.label}"
        if op == OP_EQ_PRESET_SET:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"EQ Preset Set ACK: {'OK' if ok else format_hex(p)}"
        if op == OP_CUSTOM_EQ_GET and len(p) >= 2:
            state.custom_eq = decode_custom_eq(p)
            name_part = f" '{state.custom_eq.name}'" if state.custom_eq.name else ""
            return f"Custom EQ ({len(state.custom_eq.bands)} bands{name_part})"
        if op == OP_CUSTOM_EQ_SET_BAND:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"EQ Band Set ACK: {'OK' if ok else format_hex(p)}"
        if op == OP_CUSTOM_EQ_SET_META:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"EQ Meta Set ACK: {'OK' if ok else format_hex(p)}"
        if op == OP_LDAC_GET and len(p) >= 1:
            state.ldac_mode = decode_ldac(p)
            return f"LDAC = {state.ldac_mode.label}"
        if op == OP_LDAC_SET:
            return f"LDAC Set ACK: {format_hex(p)}"
        if op == OP_PROMPT_TONE_GET and len(p) >= 2:
            state.prompt_tone_enabled = decode_prompt_tone(p)
            return f"BT Prompt Tone = {'On' if state.prompt_tone_enabled else 'Off'}"
        if op == OP_PROMPT_TONE_SET:
            ok = len(p) >= 1 and p[0] == 0x01
            return f"Prompt Tone ACK: {'OK' if ok else format_hex(p)}"
        if op == OP_SMART_LIGHT_GET and len(p) >= 3:
            state.smart_light = decode_smart_light(p)
            return (
                f"Smart Light = {state.smart_light.timer.label}, "
                f"{state.smart_light.sensitivity.label}"
            )
        if op == OP_SMART_LIGHT_SET and len(p) >= 3:
            state.smart_light = decode_smart_light(p)
            return (
                f"Smart Light ACK = {state.smart_light.timer.label}, "
                f"{state.smart_light.sensitivity.label}"
            )
        if op == OP_AUDIO_DECODING_GET and len(p) >= 1:
            status, raw_val = decode_audio_decoding(p)
            state.audio_decoding = status
            state.audio_decoding_raw = raw_val
            return f"Decoding = {status.label if status else f'0x{raw_val:02X}'}"
        if op == OP_A2DP_STATE_GET and len(p) >= 1:
            a2dp, raw_val = decode_a2dp_state(p)
            state.a2dp_state = a2dp
            state.a2dp_state_raw = raw_val
            return f"A2DP = {a2dp.label if a2dp else f'0x{raw_val:02X}'}"
    except Exception as exc:
        return f"{frame.opcode_name} (parse error: {exc})"

    return f"{frame.opcode_name} [{len(p)}B]"


def describe_tx_frame(frame_bytes: bytes) -> str:
    """Return a concise summary for an outgoing frame."""
    try:
        frame = parse_frame(frame_bytes)
    except ValueError:
        return f"RAW ({len(frame_bytes)}B)"
    op = frame.opcode
    p = frame.payload
    if op == OP_INPUT_SET and len(p) >= 2:
        try:
            return f"Set Input -> {InputSource(p[1]).label}"
        except ValueError:
            pass
    if op == OP_VOLUME_SET and len(p) >= 1:
        return f"Set Volume -> {p[0]}"
    if op == OP_EQ_PRESET_SET and len(p) >= 1:
        try:
            return f"Set EQ Preset -> {EqPreset(p[0]).label}"
        except ValueError:
            pass
    if op == OP_CUSTOM_EQ_SET_BAND and len(p) == 6:
        band = EqBand.from_bytes(p)
        return f"Set EQ Band {band.index}: {format_freq_label(band.freq_hz)} {band.gain_db:+.1f} dB (Q={band.q_val})"
    if op == OP_LDAC_SET and len(p) >= 1:
        try:
            return f"Set LDAC -> {LdacMode(p[0]).label}"
        except ValueError:
            pass
    if op == OP_SMART_LIGHT_SET and len(p) >= 3:
        try:
            return (
                f"Set Smart Light -> {SmartLightTimer(p[1]).label}, "
                f"{SmartLightSensitivity(p[2]).label}"
            )
        except ValueError:
            pass
    if op == OP_PROMPT_TONE_SET and len(p) >= 3:
        return f"Set BT Prompt Tone -> {'On' if p[2] else 'Off'}"
    if op == OP_MEDIA_ACTION and len(p) >= 1:
        try:
            return f"Media -> {MediaAction(p[0]).label}"
        except ValueError:
            pass
    if op == OP_NAME_SET:
        return f"Rename -> '{p.decode('utf-8', errors='replace')}'"
    return frame.opcode_name
