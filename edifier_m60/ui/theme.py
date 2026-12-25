"""Windows 11 Fluent Dark theme stylesheet and programmatic speaker app icon."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient

# Color tokens
BG_BASE = "#111318"
BG_SIDEBAR = "#14171D"
BG_CARD = "#1A1D24"
BG_CARD_ALT = "#20242D"
BG_INPUT = "#151820"
BORDER_SUBTLE = "#282D38"
BORDER_STRONG = "#363D4C"

TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"
TEXT_MUTED = "#6B7280"

ACCENT_BLUE = "#3B82F6"
ACCENT_BLUE_HOVER = "#2563EB"
ACCENT_RED = "#EF4444"
ACCENT_GREEN = "#10B981"
ACCENT_AMBER = "#F59E0B"
ACCENT_PURPLE = "#8B5CF6"

FLUENT_DARK_QSS = f"""
QWidget {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {BG_BASE};
}}

#RootContainer {{
    background-color: {BG_BASE};
}}

#Sidebar {{
    background-color: {BG_SIDEBAR};
    border-right: 1px solid {BORDER_SUBTLE};
}}

#TopHeader {{
    background-color: {BG_SIDEBAR};
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

#AppBrandTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
    letter-spacing: 0.2px;
}}

#AppBrandSubtitle {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}

#PageTitle {{
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}

#PageSubtitle {{
    font-size: 12px;
    color: {TEXT_SECONDARY};
}}

QPushButton#NavButton {{
    text-align: left;
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid transparent;
    background-color: transparent;
    color: {TEXT_SECONDARY};
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: #1F2430;
    color: {TEXT_PRIMARY};
}}

QPushButton#NavButton:checked {{
    background-color: #1E293B;
    border: 1px solid #2D3E58;
    color: #FFFFFF;
    font-weight: 600;
}}

#FluentCard {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 12px;
}}

#CardTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}

#CardSubtitle {{
    font-size: 11px;
    color: {TEXT_SECONDARY};
}}

#MetricValue {{
    font-size: 28px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}

#BadgePill {{
    background-color: #202634;
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    color: {TEXT_SECONDARY};
}}

#BadgeHiRes {{
    background-color: rgba(245, 158, 11, 0.14);
    border: 1px solid rgba(245, 158, 11, 0.45);
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
    color: #FBBF24;
}}

#StatusBarLabel {{
    font-size: 11px;
    color: {TEXT_SECONDARY};
}}

QPushButton {{
    background-color: #232833;
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 7px 14px;
    color: {TEXT_PRIMARY};
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: #2B3140;
    border-color: #464F63;
}}

QPushButton:pressed {{
    background-color: #1D212B;
}}

QPushButton:disabled {{
    background-color: #181B22;
    border-color: #242832;
    color: #555D6D;
}}

QPushButton#PrimaryButton {{
    background-color: {ACCENT_BLUE};
    border: 1px solid #60A5FA;
    color: #FFFFFF;
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {ACCENT_BLUE_HOVER};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #1E3A5F;
    border-color: #274469;
    color: #7D95B5;
}}

QPushButton#DangerButton {{
    background-color: rgba(239, 68, 68, 0.14);
    border: 1px solid rgba(239, 68, 68, 0.5);
    color: #FCA5A5;
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{
    background-color: rgba(239, 68, 68, 0.25);
    color: #FEE2E2;
}}

QPushButton#DangerButton:disabled {{
    background-color: #1C1B1E;
    border-color: #2E292B;
    color: #5C5254;
}}

QPushButton#WarningButton {{
    background-color: rgba(245, 158, 11, 0.14);
    border: 1px solid rgba(245, 158, 11, 0.45);
    color: #FCD34D;
    font-weight: 600;
}}

QPushButton#WarningButton:hover {{
    background-color: rgba(245, 158, 11, 0.24);
}}

QPushButton#SegButton {{
    background-color: #151820;
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 7px;
    padding: 7px 14px;
    color: {TEXT_SECONDARY};
    font-weight: 500;
}}

QPushButton#SegButton:hover {{
    background-color: #212632;
    color: {TEXT_PRIMARY};
}}

QPushButton#SegButton:checked {{
    background-color: #2563EB;
    border: 1px solid #60A5FA;
    color: #FFFFFF;
    font-weight: 600;
}}

QPushButton#SegButton:disabled {{
    color: #4F5665;
    background-color: #14171D;
}}

QPushButton#SourceCardButton {{
    background-color: #151820;
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 10px;
    padding: 12px 14px;
    color: {TEXT_SECONDARY};
    font-size: 13px;
    font-weight: 600;
    text-align: center;
}}

QPushButton#SourceCardButton:hover {{
    background-color: #1E232E;
    color: {TEXT_PRIMARY};
}}

QPushButton#IconRoundButton {{
    background-color: #232833;
    border: 1px solid {BORDER_STRONG};
    border-radius: 18px;
    min-width: 36px;
    max-width: 36px;
    min-height: 36px;
    max-height: 36px;
    padding: 0px;
    font-size: 15px;
    font-weight: 600;
}}

QPushButton#IconRoundButton:hover {{
    background-color: #2F3647;
}}

QLineEdit, QSpinBox, QComboBox {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 6px 10px;
    color: {TEXT_PRIMARY};
    selection-background-color: {ACCENT_BLUE};
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {ACCENT_BLUE};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_CARD_ALT};
    border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT_BLUE};
    color: {TEXT_PRIMARY};
    padding: 4px;
}}

QSlider::groove:horizontal {{
    height: 6px;
    background: #282E3B;
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {ACCENT_BLUE};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: #FFFFFF;
    border: 2px solid {ACCENT_BLUE};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}}

QSlider::handle:horizontal:hover {{
    background: #DBEAFE;
}}

QSlider::handle:horizontal:disabled {{
    background: #4B5563;
    border-color: #374151;
}}

QSlider::groove:vertical {{
    width: 6px;
    background: #282E3B;
    border-radius: 3px;
}}

QSlider::add-page:vertical {{
    background: {ACCENT_BLUE};
    border-radius: 3px;
}}

QSlider::handle:vertical {{
    background: #FFFFFF;
    border: 2px solid {ACCENT_BLUE};
    width: 16px;
    height: 16px;
    margin: 0 -6px;
    border-radius: 9px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #303746;
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: #424C61;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QListWidget, QTableWidget, QPlainTextEdit {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
    color: {TEXT_PRIMARY};
    gridline-color: #232833;
}}

QListWidget::item {{
    padding: 8px 10px;
    border-radius: 6px;
}}

QListWidget::item:selected {{
    background-color: rgba(59, 130, 246, 0.25);
    color: #FFFFFF;
}}

QListWidget::item:hover {{
    background-color: #1F2430;
}}

QHeaderView::section {{
    background-color: #1B1F28;
    color: {TEXT_SECONDARY};
    border: none;
    border-bottom: 1px solid {BORDER_SUBTLE};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QToolTip {{
    background-color: #202531;
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 12px;
}}

QCheckBox {{
    spacing: 8px;
    color: {TEXT_PRIMARY};
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {BORDER_STRONG};
    background-color: {BG_INPUT};
}}

QCheckBox::indicator:checked {{
    background-color: {ACCENT_BLUE};
    border-color: #60A5FA;
}}

QMenu {{
    background-color: #1E222B;
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 6px;
}}

QMenu::item {{
    padding: 6px 22px 6px 12px;
    border-radius: 5px;
    color: {TEXT_PRIMARY};
}}

QMenu::item:selected {{
    background-color: {ACCENT_BLUE};
    color: #FFFFFF;
}}

QMenu::separator {{
    height: 1px;
    background-color: {BORDER_SUBTLE};
    margin: 4px 8px;
}}
"""


_APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _render_app_icon_pixmap(dot_color: str | None, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = float(size)
    # Cabinet shadow/body
    body_rect = QRectF(s * 0.16, s * 0.06, s * 0.68, s * 0.88)
    cab_grad = QLinearGradient(body_rect.topLeft(), body_rect.bottomRight())
    cab_grad.setColorAt(0.0, QColor("#2D3442"))
    cab_grad.setColorAt(1.0, QColor("#151921"))
    p.setBrush(cab_grad)
    p.setPen(QPen(QColor("#4B5563"), max(1.2, s * 0.025)))
    p.drawRoundedRect(body_rect, s * 0.14, s * 0.14)

    # Top tweeter
    tw_center = QPointF(s * 0.5, s * 0.28)
    tw_r = s * 0.115
    p.setBrush(QColor("#111318"))
    p.setPen(QPen(QColor("#60A5FA"), max(1.0, s * 0.02)))
    p.drawEllipse(tw_center, tw_r, tw_r)
    p.setBrush(QColor("#3B82F6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(tw_center, tw_r * 0.42, tw_r * 0.42)

    # Bottom woofer
    wf_center = QPointF(s * 0.5, s * 0.64)
    wf_r = s * 0.21
    p.setBrush(QColor("#0F1218"))
    p.setPen(QPen(QColor("#4B5563"), max(1.2, s * 0.028)))
    p.drawEllipse(wf_center, wf_r, wf_r)

    cone_grad = QRadialGradient(wf_center, wf_r * 0.85)
    cone_grad.setColorAt(0.0, QColor("#0B0D12"))
    cone_grad.setColorAt(0.55, QColor("#252B36"))
    cone_grad.setColorAt(1.0, QColor("#11141B"))
    p.setBrush(cone_grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(wf_center, wf_r * 0.78, wf_r * 0.78)

    # Dust cap
    p.setBrush(QColor("#374151"))
    p.drawEllipse(wf_center, wf_r * 0.30, wf_r * 0.30)

    # Optional status dot (for tray icon)
    if dot_color:
        dot_r = s * 0.13
        dot_center = QPointF(s * 0.82, s * 0.82)
        p.setBrush(QColor(BG_BASE))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(dot_center, dot_r * 1.25, dot_r * 1.25)
        p.setBrush(QColor(dot_color))
        p.drawEllipse(dot_center, dot_r, dot_r)

    p.end()
    return pm


def create_app_icon(dot_color: str | None = None, size: int | None = None) -> QIcon:
    """Render a crisp studio-monitor speaker icon using QPainter.

    When ``size`` is omitted, populates all standard Windows DPI sizes
    (16..256 px) so taskbar, Alt+Tab, and window thumbnails stay sharp.
    """
    if size is not None:
        return QIcon(_render_app_icon_pixmap(dot_color, size))
    icon = QIcon()
    for sz in _APP_ICON_SIZES:
        icon.addPixmap(_render_app_icon_pixmap(dot_color, sz))
    return icon
