"""Automated tests for the compact Edifier M60 Speaker Widget view mode."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QPixmap, QWheelEvent
from PySide6.QtWidgets import QApplication
import pytest

from edifier_m60.config import ConfigStore
from edifier_m60.protocol import DeviceState, EqPreset, InputSource
from edifier_m60.ui.main_window import MainWindow
from edifier_m60.ui.speaker_widget import SpeakerWidgetWindow
from edifier_m60.ui.widgets.speaker_controls import AnalogVuGauge, RotaryKnob
from edifier_m60.usb_audio import UsbAudioStatus


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_rotary_knob_clamping_wheel_and_render(qapp):
    knob = RotaryKnob("HW VOL", minimum=0, maximum=16, step=1, accent_color="#3B82F6")
    knob.set_value(99)
    assert knob.value() == 16
    knob.set_value(-5)
    assert knob.value() == 0
    knob.set_value(8)

    committed: list[int] = []
    knob.value_committed.connect(committed.append)

    up_event = QWheelEvent(
        QPointF(50, 50),
        QPointF(50, 50),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    knob.wheelEvent(up_event)
    assert knob.value() == 9
    assert committed == [9]

    knob.set_override_text("MUTE")
    pm = QPixmap(knob.size())
    knob.render(pm)
    assert not pm.isNull()


def test_analog_vu_gauge_smoothing_and_render(qapp):
    g = AnalogVuGauge("L")
    g.set_level(0.8)
    assert 0.5 < g.level() <= 0.8
    prev = g.level()
    g.set_level(0.0)
    assert 0.0 < g.level() < prev

    pm = QPixmap(g.size())
    g.render(pm)
    assert not pm.isNull()


def test_speaker_widget_size_signals_and_render(qapp):
    from edifier_m60.ui.theme import ACCENT_BLUE, create_app_icon

    multi_icon = create_app_icon(ACCENT_BLUE)
    sizes = {(sz.width(), sz.height()) for sz in multi_icon.availableSizes()}
    assert (16, 16) in sizes and (32, 32) in sizes and (256, 256) in sizes

    w = SpeakerWidgetWindow(always_on_top=True)
    assert not w.windowIcon().isNull()
    # Compact monitor format: well under half width and quarter area of 1140x760 Overview
    assert w.width() < 1140 / 2
    assert (w.width() * w.height()) < (1140 * 760) * 0.25

    events: list[str] = []
    w.input_cycle_requested.connect(lambda: events.append("input"))
    w.eq_cycle_requested.connect(lambda: events.append("eq"))
    w.ble_connect_clicked.connect(lambda: events.append("ble"))
    w.expand_requested.connect(lambda: events.append("expand"))

    st = DeviceState(
        connected=True,
        input_source=InputSource.USB,
        volume=10,
        max_volume=16,
        eq_preset=EqPreset.MONITOR,
    )
    usb = UsbAudioStatus(
        connected=True,
        device_name="M60 (EDIFIER M60)",
        transport="USB-C",
        volume_scalar=0.80,
        sample_rate=96000,
        bit_depth=32,
        channels=2,
        format_label="32-bit / 96 kHz Stereo",
        is_hires=True,
        peak_left=0.68,
        peak_right=0.62,
    )
    w.update_device_state(st)
    w.update_usb_status(usb, bit_perfect_locked=False)

    w._input_switch.click()
    w._eq_switch.click()
    w._ble_btn.click()
    w._expand_btn.click()
    assert events == ["input", "eq", "ble", "expand"]

    # Ensure it paints cleanly onto a transparent pixmap
    pm = QPixmap(w.size())
    pm.fill(Qt.GlobalColor.transparent)
    w.render(pm)
    assert not pm.isNull()
    w.close()


def test_mainwindow_widget_toggle_and_cycling(qapp, tmp_path: Path):
    store = ConfigStore(tmp_path / "cfg.json")
    fake_usb = MagicMock()
    fake_usb.get_status.return_value = UsbAudioStatus(
        connected=True,
        device_name="M60 (EDIFIER M60)",
        transport="USB-C",
        volume_scalar=0.75,
        sample_rate=96000,
        bit_depth=32,
        channels=2,
        format_label="32-bit / 96 kHz Stereo",
        sessions=[],
    )
    fake_usb.get_peak_levels.return_value = (0.3, 0.3, 0.25)

    win = MainWindow(
        app=qapp,
        config_store=store,
        usb_controller=fake_usb,
        enable_tray=False,
        enable_hotkeys=False,
        enable_autoconnect=False,
    )
    try:
        win.show_speaker_widget()
        assert store.config.widget_mode is True
        assert win.speaker_widget.isVisible() is True
        assert win.isVisible() is False

        win.show_full_view()
        assert store.config.widget_mode is False
        assert win.speaker_widget.isVisible() is False
        assert win.isVisible() is True

        # Verify cycling logic with mocked BLE connection
        sent_inputs: list[InputSource] = []
        sent_eqs: list[EqPreset] = []
        win.ble.state.connected = True
        win.ble.state.input_source = InputSource.BLUETOOTH
        win.ble.state.eq_preset = EqPreset.MUSIC
        win._spawn = lambda coro: coro.close()  # prevent coroutine warning
        win.ble.set_input = lambda s: (sent_inputs.append(s) or _dummy_coro())
        win.ble.set_eq_preset = lambda p: (sent_eqs.append(p) or _dummy_coro())

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(type(win.ble), "is_connected", property(lambda _self: True))
            for src_expected in (InputSource.USB, InputSource.AUX, InputSource.BLUETOOTH):
                win._cycle_input_source()
                win.ble.state.input_source = src_expected
            assert sent_inputs == [InputSource.USB, InputSource.AUX, InputSource.BLUETOOTH]

            for eq_expected in (
                EqPreset.MONITOR,
                EqPreset.GAME,
                EqPreset.MOVIE,
                EqPreset.CUSTOMIZED,
                EqPreset.MUSIC,
            ):
                win._cycle_eq_preset()
                win.ble.state.eq_preset = eq_expected
            assert sent_eqs == [
                EqPreset.MONITOR,
                EqPreset.GAME,
                EqPreset.MOVIE,
                EqPreset.CUSTOMIZED,
                EqPreset.MUSIC,
            ]
    finally:
        win.shutdown_resources()


async def _dummy_coro():
    return True
