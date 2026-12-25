# Edifier M60 Control (Windows 11)

> **Disclaimer:** This application has **no relation, affiliation, sponsorship, or endorsement** from the official **Edifier** company. It is a completely standalone and independent development, provided **"as is" with no warranties of any kind**, express or implied.

Native Windows 11 desktop control app for **Edifier M60** USB desktop audio monitors, styled in Fluent Dark.

Combines **both** real hardware control channels exposed by the M60:

1. **USB-C Audio (Windows Core Audio / WASAPI)** — instant plug-and-play control over `EDIFIER M60` (`VID_2D99&PID_A094`).
2. **Bluetooth Low Energy (BLE GATT)** — full implementation of the verified Edifier M60 ConneX BLE control protocol (`4809f601-1a48-11e9-ab14-d663bd873d93`).

---

## Installing on Any Windows 11 PC

Share **`release\EdifierM60Control-Setup-v1.0.0.exe`** (no Python or extra runtimes needed).

- Per-user install by default (no admin rights required), with Start Menu / optional Desktop / optional Speaker Widget shortcuts, optional Start with Windows, and clean uninstall via Windows Settings → Apps.
- SHA-256 checksums are written to **`release\SHA256SUMS.txt`**.
- Note: Because the installer is not EV code-signed, Windows SmartScreen may show *"More info → Run anyway"* on first launch.

---

## Features

### Compact Speaker Widget View Mode
- Click **`Speaker Widget`** in the header bar (or right-click the **System Tray** icon → **Speaker Widget Mode**, or pass `--widget`) for a frameless upright **Edifier M60 monitor widget** (`306 × 504 px`):
  - Twin analog **L & R VU needle gauges** + live audio format readout
  - Dual brushed-metal rotary knobs: **HW VOLUME** (`0–16` BLE) & **USB-C VOL** (`0–100%` WASAPI, double-click to mute/unmute)
  - Single cycle switch for **Input Source** (`Bluetooth → USB-C → AUX`)
  - Single cycle switch for **EQ Preset** (`Music → Monitor → Game → Movie → Customized`)
  - **Connect / Disconnect BLE Control** button, always-on-top pin (`📌`), and expand button (`⤢`)

### Overview
- One-click **Input Source** switching (`Bluetooth`, `USB-C`, `AUX`) color-coded to the M60's front LED.
- **Dual Volume Control**: Speaker internal hardware amplifier (**0–16 steps** via BLE) + Windows USB-C OS volume (**0–100%** via WASAPI with `−`/`+` buttons).
- **Bit-Perfect Lock**: Locks Windows USB-C volume at 100% so all volume attenuation happens in the speaker's hardware amp.
- Real-time **Stereo L/R Peak VU Meter** with decaying peak hold and Hi-Res format badge.
- Quick **EQ Preset** selector and smart **Media Transport** (`Prev / Play / Pause / Next`).

### Equalizer
- All 5 factory/custom DSP modes: **Music, Monitor, Game, Movie, Customized**.
- Interactive **6-band Custom EQ curve editor** (`62 Hz`, `250 Hz`, `1 kHz`, `4 kHz`, `8 kHz`, `16 kHz`, **−3.0 to +3.0 dB** in **0.5 dB** steps) + synchronized vertical sliders.
- Collapsible **Advanced Band Parameters** (per-band frequency Hz and Q factor).
- Unlimited **local preset library** (*Flat Studio*, *Warm Bass*, *Vocal Clarity*, *Late Night*) + write custom EQ label/timestamp (`0x47`) to speaker memory.

### USB-C Audio
- Accurate endpoint detection (always prefers the real `VID_2D99&PID_A094` USB-C endpoint over Bluetooth A2DP).
- Live mix-format inspector (sample rate, bit depth, stereo channels, Hi-Res indicator).
- One-click **Set as Default Playback Device**, plus shortcuts to Windows Sound Settings and `mmsys.cpl`.
- Master volume (percentage & dB), mute, **L/R Stereo Balance**, peak VU meter, and **Per-App Audio Mixer**.

### Hardware & Settings
- **Smart Touch Panel Lighting (`0x84`/`0x85`)**: Auto-off timer (`5 s`, `10 s`, `20 s`, `Always On`) and proximity sensitivity (`High`, `General`, `Low`).
- **Prompt Tone (`0x86`/`0x87`)**: Toggle the Bluetooth connection chime.
- **LDAC Codec Preference (`0x48`/`0x49`)**: Disabled / 44.1–48 kHz / 96 kHz + live audio decoding status (`0x68`).
- **BLE Keep-Alive Heartbeat (45 s, enabled by default)**: keeps the BLE link active during USB-C playback.
- **Optional Auto-Reconnect (bounded 3 retries)**, Start with Windows, Minimize to System Tray, Single-Instance focus, and Global Hotkeys.

### Device & BLE + Protocol Console
- BLE scanner with exact **Edifier M60** UUID matching (`0000f600-...`), manual MAC entry, editable speaker name (`0xC9`/`0xCA`, 35 UTF-8 bytes), firmware (`0xC6`), Classic BT MAC (`0xC8`), A2DP state (`0xC3`), decoded **D8 Hardware Capabilities**, guarded maintenance commands (`0xCD`/`0xCF`/`0xCE`/`0x07`), live TX/RX hex log, and raw frame sender.

---

## Global Hotkeys (with Automatic USB-C Fallback)
| Shortcut | Action |
|---|---|
| `Ctrl + Alt + Up` | Speaker HW volume +1 (or Windows USB-C +4% when BLE is offline) |
| `Ctrl + Alt + Down` | Speaker HW volume −1 (or Windows USB-C −4% when BLE is offline) |
| `Ctrl + Alt + M` | Toggle mute (HW or Windows USB-C fallback) |
| `Ctrl + Alt + 1` | Switch input to Bluetooth |
| `Ctrl + Alt + 2` | Switch input to USB-C |
| `Ctrl + Alt + 3` | Switch input to AUX |

---

## BLE Connection & USB-C Reliability Tips

- **Close EDIFIER ConneX on your phone:** the M60 accepts only **one active BLE connection** at a time.
- **Prevent ~10 min BLE disconnects in USB-C mode:**
  1. Leave **BLE Keep-Alive Heartbeat (45 s)** **ON** (enabled by default).
  2. Open **Device Manager → Bluetooth → [Your Bluetooth Adapter] → Properties → Power Management** and uncheck *"Allow the computer to turn off this device to save power"*.
- **Note on USB-C control:** the M60's USB-C interface (`VID_2D99&PID_A094`) only provides audio (`MI_00`) and an input-only Consumer Control HID (`MI_02`, `OutputReportByteLength=0`), so DSP/EQ/input commands must travel over BLE.

---

## Running & Building from Source

```powershell
# Run in dev mode
launch.bat              # or launch_debug.bat for console output

# Run automated tests
.venv\Scripts\python.exe -m pytest -v

# Build distributable Windows 11 installer (release\EdifierM60Control-Setup-v1.0.0.exe)
.\packaging\build_installer.ps1
```

## Disclaimer

**Edifier M60 Control** has **no relation, affiliation, sponsorship, or endorsement** from Edifier Technology Co., Ltd. or any official Edifier entity. All trademarks and product names (including *Edifier*, *M60*, and *EDIFIER ConneX*) belong to their respective owners. This project is a completely standalone and independent development and is provided **"as is"**, without warranty of any kind, express or implied, including but not limited to fitness for a particular purpose or non-infringement. Use at your own risk.

## Credits

BLE protocol mapping based on the community-documented Edifier M60 reference ([`kralonur/edifier-speakers-ble`](https://github.com/kralonur/edifier-speakers-ble)).
