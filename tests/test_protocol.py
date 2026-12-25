"""Tests for every verified Edifier M60 BLE frame from the protocol reference."""

from __future__ import annotations

import pytest

from edifier_m60.protocol import (
    A2dpState,
    AudioDecodingStatus,
    DeviceState,
    EqBand,
    EqPreset,
    FrameBuffer,
    InputSource,
    LdacMode,
    MediaAction,
    SmartLightSensitivity,
    SmartLightTimer,
    apply_frame_to_state,
    build_frame,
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
    cmd_set_custom_eq_band,
    cmd_set_eq_preset,
    cmd_set_input,
    cmd_set_ldac,
    cmd_set_name,
    cmd_set_prompt_tone,
    cmd_set_smart_light,
    cmd_set_volume,
    decode_capabilities,
    decode_classic_addr,
    decode_custom_eq,
    decode_eq_preset,
    decode_firmware,
    decode_input,
    decode_ldac,
    decode_name,
    decode_prompt_tone,
    decode_smart_light,
    decode_volume,
    gain_code_to_db,
    gain_db_to_code,
    parse_frame,
)


def hx(s: str) -> bytes:
    return bytes.fromhex(s)


def test_capabilities_d8_exact_frame():
    assert cmd_get_capabilities() == hx("AA EC D8 00 00 6E")
    payload = hx("00 00 01 04 01 01 01 00 00 00 01 01 0A 13 01 00 00 20 04 03 04 30")
    caps = decode_capabilities(payload)
    assert caps.has_battery is False
    assert caps.supports_name_rw is True
    assert caps.supports_addr_read is True
    assert caps.supports_fw_read is True
    assert caps.supports_a2dp_disconnect is True
    assert caps.supports_timed_shutdown is False
    assert caps.supports_no_audio_shutdown is False
    assert caps.supports_device_off is True
    assert caps.ble_ota_flags == 0x0A
    assert caps.eq_profile_id == 19
    assert caps.supports_reset is True
    assert caps.supports_ldac is True
    assert caps.supports_source_volume is True
    assert caps.supports_hires_status is True
    assert caps.supports_smart_light_prompt is True


def test_metadata_frames_and_rename_limits():
    assert cmd_get_name() == hx("AA EC C9 00 00 5F")
    name_rx = parse_frame(hx("BB EC C9 00 0B 45 44 49 46 49 45 52 20 4D 36 30 46"))
    assert decode_name(name_rx.payload) == "EDIFIER M60"

    # CC EC alternate ACK for rename
    ack_rx = parse_frame(hx("CC EC CA 00 01 01 84"))
    assert ack_rx.is_alt_ack is True
    assert ack_rx.opcode == 0xCA
    assert ack_rx.payload == b"\x01"

    # Rename UTF-8 length validation
    assert cmd_set_name("A" * 35)
    with pytest.raises(ValueError):
        cmd_set_name("")
    with pytest.raises(ValueError):
        cmd_set_name("A" * 36)
    with pytest.raises(ValueError):
        cmd_set_name("é" * 18)  # 36 UTF-8 bytes

    assert cmd_get_firmware() == hx("AA EC C6 00 00 5C")
    fw_rx = parse_frame(hx("BB EC C6 00 03 02 04 01 77"))
    assert decode_firmware(fw_rx.payload) == "2.4.1"

    assert cmd_get_classic_addr() == hx("AA EC C8 00 00 5E")
    assert decode_classic_addr(hx("11 22 33 44 55 66")) == "11:22:33:44:55:66"


def test_input_source_group_0f():
    assert cmd_get_input() == build_frame(0x61)
    assert cmd_set_input(InputSource.BLUETOOTH) == hx("AA EC 62 00 02 0F 01 0A")
    assert cmd_set_input(InputSource.USB) == hx("AA EC 62 00 02 0F 02 0B")
    assert cmd_set_input(InputSource.AUX) == hx("AA EC 62 00 02 0F 03 0C")

    assert decode_input(parse_frame(hx("BB EC 61 00 02 0F 01 1A")).payload) == InputSource.BLUETOOTH
    assert decode_input(parse_frame(hx("BB EC 61 00 02 0F 02 1B")).payload) == InputSource.USB
    assert decode_input(parse_frame(hx("BB EC 61 00 02 0F 03 1C")).payload) == InputSource.AUX


def test_volume_0_to_16():
    assert cmd_get_volume() == hx("AA EC 66 00 00 FC")
    assert cmd_set_volume(0) == hx("AA EC 67 00 01 00 FE")
    assert cmd_set_volume(16) == hx("AA EC 67 00 01 10 0E")
    assert cmd_set_volume(99) == hx("AA EC 67 00 01 10 0E")  # clamped
    assert cmd_set_volume(-5) == hx("AA EC 67 00 01 00 FE")  # clamped

    assert decode_volume(parse_frame(hx("BB EC 67 00 02 10 00 20")).payload) == (16, 0)
    assert decode_volume(parse_frame(hx("BB EC 66 00 02 10 00 1F")).payload) == (16, 0)


def test_media_actions():
    assert cmd_media_action(MediaAction.PLAY) == hx("AA EC C2 00 01 00 59")
    assert cmd_media_action(MediaAction.PAUSE) == hx("AA EC C2 00 01 01 5A")
    assert cmd_media_action(MediaAction.NEXT) == hx("AA EC C2 00 01 04 5D")
    assert cmd_media_action(MediaAction.PREVIOUS) == hx("AA EC C2 00 01 05 5E")


def test_eq_presets():
    assert cmd_get_eq_preset() == hx("AA EC D5 00 00 6B")
    assert cmd_set_eq_preset(EqPreset.MUSIC) == hx("AA EC C4 00 01 00 5B")
    assert cmd_set_eq_preset(EqPreset.MONITOR) == hx("AA EC C4 00 01 01 5C")
    assert cmd_set_eq_preset(EqPreset.GAME) == hx("AA EC C4 00 01 02 5D")
    assert cmd_set_eq_preset(EqPreset.MOVIE) == hx("AA EC C4 00 01 03 5E")
    assert cmd_set_eq_preset(EqPreset.CUSTOMIZED) == hx("AA EC C4 00 01 04 5F")

    assert decode_eq_preset(parse_frame(hx("BB EC D5 00 01 00 7D")).payload) == EqPreset.MUSIC
    assert decode_eq_preset(parse_frame(hx("BB EC D5 00 01 01 7E")).payload) == EqPreset.MONITOR
    assert decode_eq_preset(parse_frame(hx("BB EC D5 00 01 02 7F")).payload) == EqPreset.GAME
    assert decode_eq_preset(parse_frame(hx("BB EC D5 00 01 03 80")).payload) == EqPreset.MOVIE
    assert decode_eq_preset(parse_frame(hx("BB EC D5 00 01 04 81")).payload) == EqPreset.CUSTOMIZED


def test_custom_eq_band_and_suffix():
    assert cmd_get_custom_eq() == hx("AA EC 43 00 00 D9")
    band0_plus_half = EqBand(index=0, filter_type=0x00, freq_hz=62, gain_code=7, q_val=7)
    band0_zero = EqBand(index=0, filter_type=0x00, freq_hz=62, gain_code=6, q_val=7)
    assert cmd_set_custom_eq_band(band0_plus_half) == hx("AA EC 44 00 06 00 00 00 3E 07 07 2C")
    assert cmd_set_custom_eq_band(band0_zero) == hx("AA EC 44 00 06 00 00 00 3E 06 07 2B")
    assert parse_frame(hx("BB EC 44 00 01 01 ED")).payload == b"\x01"

    assert gain_code_to_db(0) == -3.0
    assert gain_code_to_db(6) == 0.0
    assert gain_code_to_db(12) == 3.0
    assert gain_db_to_code(5.0) == 12
    assert gain_db_to_code(-9.0) == 0

    # Decode full 6-band response with 4-byte LE timestamp + UTF-8 name
    bands_raw = b"".join(
        EqBand(index=i, filter_type=0, freq_hz=f, gain_code=6 + (i % 3), q_val=7).to_bytes()
        for i, f in enumerate((62, 250, 1000, 4000, 8000, 16000))
    )
    ts_raw = (1700000000).to_bytes(4, "little")
    name_raw = b"Studio"
    state = decode_custom_eq(bytes((0x03, 0x06)) + bands_raw + ts_raw + name_raw)
    assert state.format_id == 0x03
    assert len(state.bands) == 6
    assert state.bands[2].freq_hz == 1000
    assert state.timestamp == 1700000000
    assert state.name == "Studio"


def test_ldac_prompt_light_decoding_a2dp():
    assert cmd_get_ldac() == hx("AA EC 48 00 00 DE")
    assert cmd_set_ldac(LdacMode.OFF) == hx("AA EC 49 00 01 00 E0")
    assert cmd_set_ldac(LdacMode.KHZ_48) == hx("AA EC 49 00 01 01 E1")
    assert cmd_set_ldac(LdacMode.KHZ_96) == hx("AA EC 49 00 01 02 E2")
    assert decode_ldac(parse_frame(hx("BB EC 48 00 01 02 F2")).payload) == LdacMode.KHZ_96

    assert cmd_get_prompt_tone() == hx("AA EC 86 00 00 1C")
    assert cmd_set_prompt_tone(False) == hx("AA EC 87 00 03 02 01 00 23")
    assert cmd_set_prompt_tone(True) == hx("AA EC 87 00 03 02 01 01 24")
    assert decode_prompt_tone(parse_frame(hx("BB EC 86 00 02 02 00 31")).payload) is False
    assert decode_prompt_tone(parse_frame(hx("BB EC 86 00 02 02 01 32")).payload) is True

    assert cmd_get_smart_light() == hx("AA EC 84 00 00 1A")
    assert cmd_set_smart_light(SmartLightTimer.SEC_10, SmartLightSensitivity.GENERAL) == hx(
        "AA EC 85 00 03 03 01 01 23"
    )
    sl_ack = parse_frame(hx("BB EC 85 00 03 03 01 01 34"))
    sl_qry = parse_frame(hx("BB EC 84 00 03 03 01 01 33"))
    for fr in (sl_ack, sl_qry):
        sl = decode_smart_light(fr.payload)
        assert sl.timer == SmartLightTimer.SEC_10
        assert sl.sensitivity == SmartLightSensitivity.GENERAL

    assert cmd_get_a2dp_state() == hx("AA EC C3 00 00 59")
    assert cmd_get_audio_decoding() == hx("AA EC 68 00 00 FE")

    st = DeviceState()
    apply_frame_to_state(parse_frame(hx("BB EC C3 00 01 03 6E")), st)
    assert st.a2dp_state == A2dpState.CLOSED
    apply_frame_to_state(parse_frame(hx("BB EC 68 00 01 00 10")), st)
    assert st.audio_decoding == AudioDecodingStatus.STANDARD


def test_frame_buffer_fragmentation_concatenation_and_noise():
    fb = FrameBuffer()
    f1 = hx("BB EC 66 00 02 10 08 27")
    f2 = hx("CC EC CA 00 01 01 84")
    noise = hx("DE AD BE EF")
    bad_cs = hx("BB EC 66 00 02 10 08 FF")

    stream = noise + f1[:4]
    assert fb.feed(stream) == []
    out = fb.feed(f1[4:] + f2)
    assert len(out) == 2
    assert out[0].opcode == 0x66
    assert out[0].payload == hx("10 08")
    assert out[1].opcode == 0xCA
    assert out[1].is_alt_ack is True

    # Invalid checksum must be rejected safely without killing buffer
    assert fb.feed(bad_cs) == []
    assert fb.checksum_errors == 1
    out2 = fb.feed(f1)
    assert len(out2) == 1
    assert out2[0].opcode == 0x66
