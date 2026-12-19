"""Colour palettes, fonts and the application style sheet."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from focus_exe.core.models import Phase


@dataclass(frozen=True, slots=True)
class Palette:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    surface3: str
    border: str
    text: str
    muted: str
    faint: str
    success: str
    warning: str
    danger: str
    short_break: str
    long_break: str


DARK = Palette(
    name="dark",
    bg="#0e1015",
    sidebar="#12151b",
    surface="#171a22",
    surface2="#1e222c",
    surface3="#272c38",
    border="#252a35",
    text="#e8eaf0",
    muted="#8d95a8",
    faint="#596075",
    success="#22c55e",
    warning="#f59e0b",
    danger="#ef4444",
    short_break="#2dd4bf",
    long_break="#60a5fa",
)

LIGHT = Palette(
    name="light",
    bg="#f4f5f8",
    sidebar="#eceef3",
    surface="#ffffff",
    surface2="#f1f3f7",
    surface3="#e5e8ee",
    border="#dfe3ea",
    text="#151821",
    muted="#5b6374",
    faint="#9aa1b1",
    success="#16a34a",
    warning="#d97706",
    danger="#dc2626",
    short_break="#0d9488",
    long_break="#2563eb",
)

FONT_FAMILIES = ["Inter", "Inter Variable", "Segoe UI Variable Text", "Segoe UI", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans"]


def _pick_family() -> str:
    available = set(QFontDatabase.families())
    for family in FONT_FAMILIES:
        if family in available:
            return family
    return QApplication.font().family()


def mix(c1: str | QColor, c2: str | QColor, t: float) -> QColor:
    a, b = QColor(c1), QColor(c2)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


def with_alpha(color: str | QColor, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def rgba(color: str | QColor, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.3f})"


class ThemeManager(QObject):
    """Holds the active palette + accent and re-styles the application on change."""

    changed = Signal()
    _instance: "ThemeManager | None" = None

    def __init__(self) -> None:
        super().__init__()
        self.palette: Palette = DARK
        self.accent = QColor("#8b5cf6")
        self.family = "Sans Serif"

    @classmethod
    def instance(cls) -> "ThemeManager":
        if cls._instance is None:
            cls._instance = ThemeManager()
        return cls._instance

    # ----------------------------------------------------------------- colours
    def accent_hover(self) -> QColor:
        return self.accent.lighter(112) if self.palette.name == "dark" else self.accent.darker(108)

    def on_accent(self) -> QColor:
        a = self.accent
        luminance = 0.2126 * a.redF() + 0.7152 * a.greenF() + 0.0722 * a.blueF()
        return QColor("#0e1015") if luminance > 0.6 else QColor("#ffffff")

    def phase_color(self, phase: Phase) -> QColor:
        if phase is Phase.SHORT_BREAK:
            return QColor(self.palette.short_break)
        if phase is Phase.LONG_BREAK:
            return QColor(self.palette.long_break)
        return QColor(self.accent)

    def color(self, role: str) -> QColor:
        return QColor(getattr(self.palette, role))

    def font(self, size: float, weight: QFont.Weight = QFont.Weight.Normal, tabular: bool = False) -> QFont:
        font = QFont(self.family)
        font.setPointSizeF(size)
        font.setWeight(weight)
        if tabular:
            try:
                font.setFeature(QFont.Tag("tnum"), 1)
            except (AttributeError, TypeError):
                pass
        return font

    # ------------------------------------------------------------------ apply
    def apply(self, app: QApplication, theme: str, accent: str) -> None:
        self.palette = LIGHT if theme == "light" else DARK
        self.accent = QColor(accent)
        self.family = _pick_family()
        app.setStyle("Fusion")
        base_font = QFont(self.family)
        base_font.setPointSizeF(10)
        app.setFont(base_font)
        app.setPalette(self._qpalette())
        app.setStyleSheet(self.stylesheet())
        self.changed.emit()

    def _qpalette(self) -> QPalette:
        p = self.palette
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Window, QColor(p.bg))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(p.text))
        pal.setColor(QPalette.ColorRole.Base, QColor(p.surface2))
        pal.setColor(QPalette.ColorRole.AlternateBase, QColor(p.surface))
        pal.setColor(QPalette.ColorRole.Text, QColor(p.text))
        pal.setColor(QPalette.ColorRole.Button, QColor(p.surface2))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor(p.text))
        pal.setColor(QPalette.ColorRole.Highlight, self.accent)
        pal.setColor(QPalette.ColorRole.HighlightedText, self.on_accent())
        pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(p.surface3))
        pal.setColor(QPalette.ColorRole.ToolTipText, QColor(p.text))
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(p.faint))
        pal.setColor(QPalette.ColorRole.Link, self.accent)
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
            pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(p.faint))
        return pal

    @staticmethod
    def _chevron(color: str) -> str:
        """Write a chevron SVG for combo boxes (QSS needs a file) and return its path."""
        from focus_exe.paths import cache_dir

        path = cache_dir() / f"chevron-{color.lstrip('#')}.svg"
        if not path.exists():
            path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
                '<path d="M6 9l6 6 6-6"/></svg>',
                encoding="utf-8",
            )
        return path.as_posix()

    def stylesheet(self) -> str:
        p = self.palette
        accent = self.accent.name()
        accent_hover = self.accent_hover().name()
        on_accent = self.on_accent().name()
        sel = rgba(accent, 0.22)
        return f"""
* {{ outline: none; }}
QWidget {{ color: {p.text}; font-family: "{self.family}"; }}
QMainWindow, #Root {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface3}; color: {p.text}; border: 1px solid {p.border};
            border-radius: 6px; padding: 6px 8px; }}

#Sidebar {{ background: {p.sidebar}; border-right: 1px solid {p.border}; }}
#BrandLabel {{ font-size: 15pt; font-weight: 700; letter-spacing: 0.5px; }}
#BrandDot {{ color: {accent}; }}
#PageTitle {{ font-size: 20pt; font-weight: 700; }}
#PageSubtitle, .muted, QLabel[role="muted"] {{ color: {p.muted}; }}
QLabel[role="faint"] {{ color: {p.faint}; }}
QLabel[role="section"] {{ font-size: 11.5pt; font-weight: 600; }}
QLabel[role="caption"] {{ color: {p.muted}; font-size: 9pt; letter-spacing: 1px; font-weight: 600; }}
QLabel[role="motivation"] {{ color: {p.muted}; font-style: italic; font-size: 10.5pt; }}

#Card, QFrame[card="true"] {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}
QFrame[card="true"] QLabel {{ background: transparent; }}
QFrame#Separator {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 10px;
               padding: 8px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {p.surface3}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.faint}; background: {p.surface}; }}
QPushButton[variant="primary"] {{ background: {accent}; color: {on_accent}; border: none; }}
QPushButton[variant="primary"]:hover {{ background: {accent_hover}; }}
QPushButton[variant="primary"]:disabled {{ background: {p.surface3}; color: {p.faint}; }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; }}
QPushButton[variant="ghost"]:hover {{ background: {p.surface2}; border-color: {p.border}; }}
QPushButton[variant="danger"] {{ color: {p.danger}; }}
QPushButton[variant="icon"] {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QPushButton[variant="icon"]:hover {{ background: {p.surface3}; }}
QPushButton[variant="icon"]:checked {{ background: {rgba(accent, 0.18)}; }}
QPushButton[variant="round"] {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 26px;
               min-width: 52px; max-width: 52px; min-height: 52px; max-height: 52px; padding: 0; }}
QPushButton[variant="round"]:hover {{ background: {p.surface3}; }}
QPushButton[variant="round"]:disabled {{ background: {p.surface}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox, QDateEdit {{
    background: {p.surface2}; border: 1px solid {p.border}; border-radius: 9px;
    padding: 7px 10px; selection-background-color: {sel}; selection-color: {p.text}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus {{ border-color: {accent}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QDateEdit:disabled {{ color: {p.faint}; }}
QLineEdit[flat="true"] {{ background: transparent; border: none; border-bottom: 1px solid {p.border};
               border-radius: 0; padding: 6px 2px; font-size: 13pt; font-weight: 600; }}
QLineEdit[flat="true"]:focus {{ border-bottom-color: {accent}; }}
QSpinBox::up-button, QSpinBox::down-button, QDateEdit::up-button, QDateEdit::down-button {{ width: 0; border: none; }}
QSpinBox, QDateEdit {{ padding-right: 10px; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 26px; subcontrol-position: center right; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url("{self._chevron(p.muted)}"); width: 12px; height: 12px;
    margin-right: 10px; }}
QComboBox QAbstractItemView {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 8px;
    padding: 4px; selection-background-color: {sel}; selection-color: {p.text}; outline: 0; }}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 2px 8px; border-radius: 5px; }}

QCalendarWidget QWidget {{ alternate-background-color: {p.surface2}; }}
QCalendarWidget QAbstractItemView {{ background: {p.surface}; selection-background-color: {accent};
    selection-color: {on_accent}; border: none; }}
QCalendarWidget QToolButton {{ background: transparent; color: {p.text}; border: none; padding: 6px; font-weight: 600; }}
QCalendarWidget #qt_calendar_navigationbar {{ background: {p.surface2}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {p.faint}; background: {p.surface2}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; }}

QSlider::groove:horizontal {{ height: 4px; background: {p.surface3}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {p.text}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}

QProgressBar {{ background: {p.surface3}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.surface3}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.faint}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.surface3}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QTableView {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px;
    gridline-color: transparent; selection-background-color: {sel}; selection-color: {p.text};
    alternate-background-color: {p.surface}; padding: 4px; }}
QTableView::item {{ padding: 0 8px; border-bottom: 1px solid {p.border}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {p.surface}; color: {p.muted}; border: none; border-bottom: 1px solid {p.border};
    padding: 10px 8px; font-weight: 600; font-size: 9pt; }}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}

QMenu {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {sel}; }}
QMenu::item:disabled {{ color: {p.faint}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 4px; }}

QMessageBox, QDialog {{ background: {p.surface}; }}
QDialog QPushButton {{ min-width: 80px; }}
QColorDialog QWidget {{ background: {p.surface}; }}
"""


def theme() -> ThemeManager:
    return ThemeManager.instance()
