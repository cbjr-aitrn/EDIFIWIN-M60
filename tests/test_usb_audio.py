"""Read-only smoke test against the live connected Edifier M60 USB-C endpoint."""

from __future__ import annotations

import pytest

from edifier_m60.usb_audio import HAS_WASAPI, UsbAudioController


@pytest.mark.skipif(not HAS_WASAPI, reason="WASAPI not available")
def test_live_m60_usb_audio_read_only():
    ctl = UsbAudioController()
    status = ctl.get_status(include_sessions=True)
    # In some environments the speaker could be unplugged; assert valid structure always.
    assert 0.0 <= status.volume_scalar <= 1.0
    assert -1.0 <= status.balance <= 1.0
    assert 0.0 <= status.peak_left <= 1.0
    assert 0.0 <= status.peak_right <= 1.0
    assert status.transport in ("", "USB-C", "Bluetooth")
    if status.connected:
        assert "M60" in status.device_name.upper()
        assert status.sample_rate >= 0
        assert status.format_label != ""
        assert status.transport in ("USB-C", "Bluetooth")
