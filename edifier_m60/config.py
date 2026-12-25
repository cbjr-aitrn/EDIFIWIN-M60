"""Persistent settings and custom 6-band EQ preset storage."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
from typing import Any

from .protocol import CUSTOM_EQ_BAND_COUNT, DEFAULT_EQ_BAND_FREQS, CUSTOM_EQ_DEFAULT_Q, EqBand, gain_db_to_code


def default_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "EdifierM60Control" / "config.json"
    return Path.home() / ".edifier_m60_control" / "config.json"


@dataclass
class SavedEqPreset:
    name: str
    gains_db: list[float]
    freqs_hz: list[int] = field(default_factory=lambda: list(DEFAULT_EQ_BAND_FREQS))
    q_values: list[int] = field(default_factory=lambda: [CUSTOM_EQ_DEFAULT_Q] * CUSTOM_EQ_BAND_COUNT)

    def to_eq_bands(self) -> list[EqBand]:
        bands: list[EqBand] = []
        for i in range(CUSTOM_EQ_BAND_COUNT):
            freq = self.freqs_hz[i] if i < len(self.freqs_hz) else DEFAULT_EQ_BAND_FREQS[i]
            gain = self.gains_db[i] if i < len(self.gains_db) else 0.0
            q_val = self.q_values[i] if i < len(self.q_values) else CUSTOM_EQ_DEFAULT_Q
            bands.append(
                EqBand(
                    index=i,
                    filter_type=0x00,
                    freq_hz=int(freq),
                    gain_code=gain_db_to_code(float(gain)),
                    q_val=int(q_val),
                )
            )
        return bands

    @classmethod
    def from_bands(cls, name: str, bands: list[EqBand]) -> "SavedEqPreset":
        ordered = sorted(bands, key=lambda b: b.index)[:CUSTOM_EQ_BAND_COUNT]
        return cls(
            name=name.strip(),
            gains_db=[round(b.gain_db * 2.0) / 2.0 for b in ordered],
            freqs_hz=[int(b.freq_hz) for b in ordered],
            q_values=[int(b.q_val) for b in ordered],
        )


def starter_eq_presets() -> list[SavedEqPreset]:
    return [
        SavedEqPreset(name="Flat Studio", gains_db=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
        SavedEqPreset(name="Warm Bass", gains_db=[2.5, 1.5, 0.0, -0.5, 0.5, 1.0]),
        SavedEqPreset(name="Vocal Clarity", gains_db=[-1.0, 0.0, 1.5, 2.5, 1.5, 0.5]),
        SavedEqPreset(name="Late Night", gains_db=[-2.0, -1.0, 0.5, 1.0, 0.0, -1.5]),
    ]


@dataclass
class AppConfig:
    config_version: int = 3
    last_ble_address: str = ""
    last_ble_name: str = ""
    auto_connect_ble: bool = True
    ble_keepalive_enabled: bool = True
    ble_keepalive_interval_sec: int = 45
    ble_auto_reconnect: bool = False
    minimize_to_tray: bool = True
    bit_perfect_lock: bool = False
    global_hotkeys_enabled: bool = True
    last_hw_volume_before_mute: int = 8
    widget_mode: bool = False
    widget_always_on_top: bool = True
    widget_pos_x: int | None = None
    widget_pos_y: int | None = None
    saved_eq_presets: list[SavedEqPreset] = field(default_factory=starter_eq_presets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "config_version": self.config_version,
            "last_ble_address": self.last_ble_address,
            "last_ble_name": self.last_ble_name,
            "auto_connect_ble": self.auto_connect_ble,
            "ble_keepalive_enabled": self.ble_keepalive_enabled,
            "ble_keepalive_interval_sec": self.ble_keepalive_interval_sec,
            "ble_auto_reconnect": self.ble_auto_reconnect,
            "minimize_to_tray": self.minimize_to_tray,
            "bit_perfect_lock": self.bit_perfect_lock,
            "global_hotkeys_enabled": self.global_hotkeys_enabled,
            "last_hw_volume_before_mute": self.last_hw_volume_before_mute,
            "widget_mode": self.widget_mode,
            "widget_always_on_top": self.widget_always_on_top,
            "widget_pos_x": self.widget_pos_x,
            "widget_pos_y": self.widget_pos_y,
            "saved_eq_presets": [asdict(p) for p in self.saved_eq_presets],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AppConfig":
        presets_raw = raw.get("saved_eq_presets")
        presets: list[SavedEqPreset] = []
        if isinstance(presets_raw, list):
            for item in presets_raw:
                if isinstance(item, dict) and item.get("name") and isinstance(item.get("gains_db"), list):
                    presets.append(
                        SavedEqPreset(
                            name=str(item["name"]),
                            gains_db=[float(x) for x in item["gains_db"][:CUSTOM_EQ_BAND_COUNT]],
                            freqs_hz=[
                                int(x)
                                for x in item.get("freqs_hz", list(DEFAULT_EQ_BAND_FREQS))[:CUSTOM_EQ_BAND_COUNT]
                            ],
                            q_values=[
                                int(x)
                                for x in item.get(
                                    "q_values", [CUSTOM_EQ_DEFAULT_Q] * CUSTOM_EQ_BAND_COUNT
                                )[:CUSTOM_EQ_BAND_COUNT]
                            ],
                        )
                    )
        if not presets:
            presets = starter_eq_presets()

        version = int(raw.get("config_version", 1))
        if version < 3:
            # v3 default: gentle 45 s BLE Keep-Alive enabled by default to prevent
            # idle BLE sleep in USB-C mode (auto-reconnect remains opt-in).
            keepalive_enabled = True
            keepalive_interval = 45
            auto_reconnect = False
        else:
            keepalive_enabled = bool(raw.get("ble_keepalive_enabled", True))
            keepalive_interval = max(10, min(180, int(raw.get("ble_keepalive_interval_sec", 45))))
            auto_reconnect = bool(raw.get("ble_auto_reconnect", False))

        return cls(
            config_version=3,
            last_ble_address=str(raw.get("last_ble_address", "")),
            last_ble_name=str(raw.get("last_ble_name", "")),
            auto_connect_ble=bool(raw.get("auto_connect_ble", True)),
            ble_keepalive_enabled=keepalive_enabled,
            ble_keepalive_interval_sec=keepalive_interval,
            ble_auto_reconnect=auto_reconnect,
            minimize_to_tray=bool(raw.get("minimize_to_tray", True)),
            bit_perfect_lock=bool(raw.get("bit_perfect_lock", False)),
            global_hotkeys_enabled=bool(raw.get("global_hotkeys_enabled", True)),
            last_hw_volume_before_mute=max(1, min(16, int(raw.get("last_hw_volume_before_mute", 8)))),
            widget_mode=bool(raw.get("widget_mode", False)),
            widget_always_on_top=bool(raw.get("widget_always_on_top", True)),
            widget_pos_x=int(raw["widget_pos_x"]) if raw.get("widget_pos_x") is not None else None,
            widget_pos_y=int(raw["widget_pos_y"]) if raw.get("widget_pos_y") is not None else None,
            saved_eq_presets=presets,
        )


class ConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else default_config_path()
        self.config = self.load()

    def load(self) -> AppConfig:
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return AppConfig.from_dict(data)
        except Exception:
            pass
        return AppConfig()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.config.to_dict(), indent=2), encoding="utf-8")

    def upsert_preset(self, preset: SavedEqPreset) -> None:
        clean_name = preset.name.strip()
        if not clean_name:
            raise ValueError("Preset name cannot be empty.")
        preset.name = clean_name
        for idx, existing in enumerate(self.config.saved_eq_presets):
            if existing.name.lower() == clean_name.lower():
                self.config.saved_eq_presets[idx] = preset
                self.save()
                return
        self.config.saved_eq_presets.append(preset)
        self.save()

    def delete_preset(self, name: str) -> bool:
        before = len(self.config.saved_eq_presets)
        self.config.saved_eq_presets = [
            p for p in self.config.saved_eq_presets if p.name.lower() != name.strip().lower()
        ]
        changed = len(self.config.saved_eq_presets) != before
        if changed:
            self.save()
        return changed
