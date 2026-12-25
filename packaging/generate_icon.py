"""Generate multi-resolution Windows icon (assets/app_icon.ico) from the app's QPainter icon."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

from edifier_m60.ui.theme import ACCENT_BLUE, create_app_icon


def main() -> int:
    app = QApplication.instance() or QApplication([])
    icon = create_app_icon(ACCENT_BLUE, 256)
    pm = icon.pixmap(256, 256)

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.ReadWrite)
    pm.save(buf, "PNG")
    png_bytes = bytes(buf.data())
    buf.close()

    assets_dir = ROOT / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    png_path = assets_dir / "app_icon.png"
    ico_path = assets_dir / "app_icon.ico"
    png_path.write_bytes(png_bytes)

    img = Image.open(png_path).convert("RGBA")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(ico_path, format="ICO", sizes=sizes)
    print(f"Generated {ico_path} ({ico_path.stat().st_size:,} bytes) with sizes {sizes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
