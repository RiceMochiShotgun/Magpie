from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPalette, QScreen
from PySide6.QtWidgets import QAbstractButton, QLayout, QWidget

ICONS = Path(__file__).parent / "icons"

BACKGROUND = "#151517"
SIDEBAR = "#1a1a1d"
SURFACE = "#1f1f23"
SURFACE_HOVER = "#29292e"
SURFACE_SELECTED = "#35353c"
TEXT = "#ececef"
MUTED = "#8f8f99"
ACCENT = "#e58b8b"
ACCENT_HOVER = "#eea0a0"
ON_ACCENT = "#1c1012"
# Only for the trim handles, so they stand out from the marks between them.
HANDLE = "#8bb8e5"

REFERENCE_SCREEN_HEIGHT = 1080
SMALLEST_SCALE, LARGEST_SCALE = 0.7, 2.5
ICON_SIZE = 18


class Scale:
    """How much larger everything is drawn, on top of the system's own scaling."""

    factor = 1.0


def px(size: float) -> int:
    return round(size * Scale.factor)


def scale_for(screen: QScreen, zoom: float) -> float:
    # Grows slower than the screen, so a larger monitor also shows more.
    growth = (screen.size().height() / REFERENCE_SCREEN_HEIGHT) ** 0.6
    return min(max(max(growth, 1) * zoom, SMALLEST_SCALE), LARGEST_SCALE)


def apply_scale(window: QWidget) -> None:
    window.setStyleSheet(stylesheet())
    for layout in window.findChildren(QLayout):
        if layout.property("gap") is not None:
            layout.setSpacing(px(layout.property("gap")))
            layout.setContentsMargins(*[px(layout.property("margin"))] * 4)
    for button in window.findChildren(QAbstractButton):
        button.setIconSize(QSize(px(ICON_SIZE), px(ICON_SIZE)))


def stylesheet() -> str:
    return f"""
* {{ font-size: {px(14)}px; outline: none; }}
QWidget#window {{ background: {BACKGROUND}; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QLineEdit, QPushButton {{
    border: none; border-radius: {px(10)}px; padding: 0 {px(14)}px; min-height: {px(38)}px;
}}
QLineEdit {{ background: {SURFACE}; }}
QLineEdit#link {{ min-height: {px(44)}px; }}
QLineEdit:focus {{ background: {SURFACE_HOVER}; }}
QPushButton {{ background: {SURFACE}; }}
QPushButton:hover, QPushButton:focus {{ background: {SURFACE_HOVER}; }}
QPushButton:checked {{ color: {ACCENT}; font-weight: 600; }}
QPushButton[look="quiet"] {{ background: transparent; color: {MUTED}; padding: 0 {px(6)}px; }}
QPushButton[look="quiet"]:hover, QPushButton[look="quiet"]:focus {{ color: {TEXT}; }}
QPushButton[look="quiet"][menu="true"] {{ text-align: left; padding-right: {px(16)}px; }}
QPushButton[look="highlighted"] {{
    background: transparent; color: {ACCENT}; padding: 0 {px(6)}px;
}}
QPushButton[look="zoom"] {{
    background: {BACKGROUND}; border-radius: {px(6)}px; padding: 0; min-height: 0;
}}
QPushButton[look="zoom"]:hover {{ background: {SURFACE_HOVER}; }}
QPushButton[look="screen"] {{
    background: transparent; color: {MUTED}; text-align: left; min-height: {px(42)}px;
}}
QPushButton[look="screen"]:hover, QPushButton[look="screen"]:focus {{ color: {TEXT}; }}
QPushButton[look="screen"]:checked {{ background: {SURFACE_HOVER}; color: {ACCENT}; }}
QPushButton[look="primary"] {{
    background: {ACCENT}; color: {ON_ACCENT}; font-weight: 600;
    padding: 0 {px(28)}px; min-height: {px(42)}px;
}}
QPushButton[look="primary"]:hover, QPushButton[look="primary"]:focus {{
    background: {ACCENT_HOVER};
}}
QPushButton[look="primary"]:disabled {{ background: {SURFACE}; color: {MUTED}; }}
QPushButton::menu-indicator {{
    image: url({(ICONS / "chevron.svg").as_posix()});
    width: {px(18)}px; height: {px(18)}px;
    subcontrol-position: right center; right: {px(10)}px;
}}
QPushButton[look="primary"]::menu-indicator {{
    image: url({(ICONS / "chevron-dark.svg").as_posix()});
}}
QPushButton[menu="true"] {{ padding-right: {px(32)}px; }}
QLabel, QCheckBox {{ color: {MUTED}; }}
QCheckBox {{ spacing: {px(8)}px; }}
QCheckBox:checked {{ color: {TEXT}; }}
QCheckBox::indicator {{
    width: {px(16)}px; height: {px(16)}px; border-radius: {px(5)}px; background: {BACKGROUND};
}}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ background: {SURFACE_SELECTED}; }}
QCheckBox::indicator:checked {{
    background: {ACCENT}; image: url({(ICONS / "check.svg").as_posix()});
}}
QListView {{ background: transparent; border: none; }}
QTableWidget {{ background: transparent; border: none; }}
QTableWidget::item {{ padding: 0 {px(8)}px; }}
QTableWidget::item:selected {{ background: {SURFACE_SELECTED}; color: {TEXT}; }}
QTableWidget QLineEdit {{
    min-height: 0; border-radius: {px(6)}px; padding: 0 {px(6)}px; background: {BACKGROUND};
}}
QPushButton[look="tab"] {{ background: transparent; color: {MUTED}; min-height: {px(34)}px; }}
QPushButton[look="tab"]:hover, QPushButton[look="tab"]:focus {{ color: {TEXT}; }}
QPushButton[look="tab"]:checked {{ background: {SURFACE_HOVER}; color: {ACCENT}; }}
QFrame#panel {{ background: {SURFACE}; border-radius: {px(12)}px; }}
QFrame#panel QLabel#title {{ color: {TEXT}; }}
QFrame#panel QLineEdit {{ background: {BACKGROUND}; }}
QSlider {{ min-height: {px(20)}px; }}
QSlider::groove:horizontal {{
    background: {SURFACE_SELECTED}; height: {px(4)}px; border-radius: {px(2)}px;
}}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: {px(2)}px; }}
QSlider::handle:horizontal {{
    background: {TEXT}; width: {px(12)}px; margin: -{px(4)}px 0; border-radius: {px(6)}px;
}}
QMenu {{ background: {SURFACE_HOVER}; border-radius: {px(8)}px; padding: {px(6)}px; }}
QMenu::item {{
    padding: {px(7)}px {px(24)}px {px(7)}px {px(12)}px; border-radius: {px(6)}px;
}}
QMenu::item:selected {{ background: #38383f; }}
QMenu QCheckBox {{ padding: {px(7)}px {px(24)}px {px(7)}px {px(12)}px; color: {TEXT}; }}
QMenu::indicator, QListWidget::indicator {{
    width: {px(16)}px; height: {px(16)}px; border-radius: {px(5)}px; background: {BACKGROUND};
    left: {px(8)}px;
}}
QMenu::indicator:checked, QListWidget::indicator:checked {{
    background: {ACCENT}; image: url({(ICONS / "check.svg").as_posix()});
}}
QListWidget::indicator {{ left: 0; background: {SURFACE_SELECTED}; }}
QListWidget::item {{ min-height: {px(34)}px; padding: 0 {px(6)}px; border-radius: {px(8)}px; }}
QListWidget::item:hover {{ background: {SURFACE}; }}
QScrollBar:vertical {{ background: transparent; width: {px(8)}px; }}
QScrollBar::handle:vertical {{
    background: #3a3a41; border-radius: {px(4)}px; min-height: {px(32)}px;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; height: 0;
}}
QToolTip {{ background: {SURFACE_HOVER}; color: {TEXT}; border: none; padding: {px(6)}px; }}
"""


def icon(name: str) -> QIcon:
    return QIcon(str(ICONS / f"{name}.svg"))


def dark_palette() -> QPalette:
    palette = QPalette(QColor(SURFACE), QColor(BACKGROUND))
    for role, color in (
        (QPalette.ColorRole.Base, SURFACE),
        (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.ButtonText, TEXT),
        (QPalette.ColorRole.PlaceholderText, MUTED),
        (QPalette.ColorRole.Highlight, ACCENT),
        (QPalette.ColorRole.HighlightedText, ON_ACCENT),
    ):
        palette.setColor(role, QColor(color))
    return palette
