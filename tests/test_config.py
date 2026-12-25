"""Tests for config persistence and custom EQ preset CRUD."""

from __future__ import annotations

from pathlib import Path

from edifier_m60.config import ConfigStore, SavedEqPreset


def test_config_roundtrip_and_preset_crud(tmp_path: Path):
    cfg_path = tmp_path / "config.json"
    store = ConfigStore(cfg_path)
    assert len(store.config.saved_eq_presets) == 4  # starter presets
    assert store.config.config_version == 3
    assert store.config.ble_keepalive_enabled is True
    assert store.config.ble_keepalive_interval_sec == 45
    assert store.config.ble_auto_reconnect is False

    store.config.last_ble_address = "11:22:33:44:55:66"
    store.config.last_ble_name = "EDIFIER M60"
    store.config.bit_perfect_lock = True
    store.config.minimize_to_tray = False
    store.config.ble_keepalive_enabled = True
    store.config.ble_keepalive_interval_sec = 60
    store.config.ble_auto_reconnect = True
    store.config.widget_mode = True
    store.config.widget_always_on_top = False
    store.config.widget_pos_x = 120
    store.config.widget_pos_y = 240
    store.save()

    store2 = ConfigStore(cfg_path)
    assert store2.config.last_ble_address == "11:22:33:44:55:66"
    assert store2.config.last_ble_name == "EDIFIER M60"
    assert store2.config.bit_perfect_lock is True
    assert store2.config.minimize_to_tray is False
    assert store2.config.ble_keepalive_enabled is True
    assert store2.config.ble_keepalive_interval_sec == 60
    assert store2.config.ble_auto_reconnect is True
    assert store2.config.widget_mode is True
    assert store2.config.widget_always_on_top is False
    assert store2.config.widget_pos_x == 120
    assert store2.config.widget_pos_y == 240

    custom = SavedEqPreset(name="Desk Test", gains_db=[1.5, 0.5, 0.0, -0.5, 1.0, 2.0])
    store2.upsert_preset(custom)
    assert any(p.name == "Desk Test" for p in store2.config.saved_eq_presets)

    # Update existing case-insensitively
    updated = SavedEqPreset(name="desk test", gains_db=[0.0] * 6)
    store2.upsert_preset(updated)
    matches = [p for p in store2.config.saved_eq_presets if p.name.lower() == "desk test"]
    assert len(matches) == 1
    assert matches[0].gains_db == [0.0] * 6

    assert store2.delete_preset("Desk Test") is True
    assert store2.delete_preset("NonExistent") is False


def test_config_v2_to_v3_migration_enables_keepalive_default(tmp_path: Path):
    import json

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "config_version": 2,
                "last_ble_address": "6C:16:20:C8:C5:83",
                "last_ble_name": "EDIFIER M60",
                "ble_keepalive_enabled": False,
                "ble_keepalive_interval_sec": 20,
                "ble_auto_reconnect": True,
                "bit_perfect_lock": True,
            }
        ),
        encoding="utf-8",
    )
    migrated = ConfigStore(cfg_path).config
    assert migrated.config_version == 3
    assert migrated.last_ble_address == "6C:16:20:C8:C5:83"
    assert migrated.last_ble_name == "EDIFIER M60"
    assert migrated.bit_perfect_lock is True
    assert migrated.ble_keepalive_enabled is True
    assert migrated.ble_keepalive_interval_sec == 45
    assert migrated.ble_auto_reconnect is False
