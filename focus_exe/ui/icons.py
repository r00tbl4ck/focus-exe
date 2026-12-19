"""Vector icon set (original line icons on a 24x24 grid) rendered to any colour/size."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_S = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'

ICONS: dict[str, str] = {
    # transport
    "play": '<path d="M7.5 4.8v14.4a1 1 0 0 0 1.5.86l11.2-7.2a1 1 0 0 0 0-1.72L9 3.94a1 1 0 0 0-1.5.86z" fill="currentColor" stroke="none"/>',
    "pause": '<rect x="6" y="4.5" width="4" height="15" rx="1.3" fill="currentColor" stroke="none"/><rect x="14" y="4.5" width="4" height="15" rx="1.3" fill="currentColor" stroke="none"/>',
    "reset": '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3.5 3.5V8H8"/>',
    "skip": '<path d="M5 5.6v12.8a.9.9 0 0 0 1.4.74l9.3-6.4a.9.9 0 0 0 0-1.48L6.4 4.86A.9.9 0 0 0 5 5.6z" fill="currentColor" stroke="none"/><path d="M19.5 5v14"/>',
    # navigation
    "timer": '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 10v3.5l2.5 2"/><path d="M9.5 2.5h5"/><path d="M18.5 6.5l1.5-1.5"/>',
    "chart": '<path d="M3 20.5h18"/><rect x="5" y="11" width="3" height="7" rx="1"/><rect x="10.5" y="5" width="3" height="13" rx="1"/><rect x="16" y="8.5" width="3" height="9.5" rx="1"/>',
    "history": '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3.5 3.5V8H8"/><path d="M12 7.5V12l3 2"/>',
    "trophy": '<path d="M8 21h8"/><path d="M12 16.5V21"/><path d="M7 3.5h10v5.5a5 5 0 0 1-10 0z"/><path d="M17 5h2.5a.5.5 0 0 1 .5.5V7a3.5 3.5 0 0 1-3.5 3.5"/><path d="M7 5H4.5a.5.5 0 0 0-.5.5V7a3.5 3.5 0 0 0 3.5 3.5"/>',
    "settings": '<path d="M4 7h9"/><path d="M17 7h3"/><circle cx="15" cy="7" r="2"/><path d="M4 17h3"/><path d="M11 17h9"/><circle cx="9" cy="17" r="2"/>',
    # window
    "mini": '<rect x="2.5" y="4.5" width="19" height="15" rx="2.5"/><rect x="12" y="11.5" width="7" height="5.5" rx="1.2" fill="currentColor" stroke="none"/>',
    "pin": '<path d="M12 16.5V22"/><path d="M8.5 3h7l-1 5.5 3.5 4v2h-12v-2l3.5-4z"/>',
    "expand": '<path d="M14.5 3.5H20.5V9.5"/><path d="M9.5 20.5H3.5V14.5"/><path d="M20.5 3.5l-7 7"/><path d="M3.5 20.5l7-7"/>',
    "close": '<path d="M6 6l12 12"/><path d="M18 6L6 18"/>',
    "minus": '<path d="M5 12h14"/>',
    "tray": '<path d="M3.5 14.5h4.5l1.5 2.5h5l1.5-2.5h4.5"/><path d="M5.5 5.5h13l2 9v4a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5v-4z"/>',
    # general
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    "download": '<path d="M12 3.5v12"/><path d="M7 10.5l5 5 5-5"/><path d="M4 20.5h16"/>',
    "folder": '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    "volume": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6"/><path d="M18.5 6.5a7.5 7.5 0 0 1 0 11"/>',
    "bell": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 21h4"/>',
    "keyboard": '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6.5 10h1M10.5 10h1M14.5 10h1M8 14h8"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.5h.01"/>',
    "edit": '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.8-.8 1.8-1.7 0-1.3-1.1-1.5-1.1-2.6 0-.9.7-1.6 1.6-1.6h2.1a4.1 4.1 0 0 0 4.1-4.1C20.5 6.6 16.7 3.5 12 3.5z"/><circle cx="7.5" cy="11.5" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="15" cy="8" r="1"/>',
    "eye_off": '<path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 21.5 12a14 14 0 0 1-2.6 3.4M6.4 6.4A14 14 0 0 0 2.5 12s3.5 7 9.5 7a9 9 0 0 0 4.4-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="7.5" ry="3"/><path d="M4.5 5.5v13c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-13"/><path d="M4.5 12c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3"/>',
    # achievements
    "spark": '<path d="M12 2.5l2.2 6.3 6.3 2.2-6.3 2.2L12 19.5l-2.2-6.3L3.5 11l6.3-2.2z"/><path d="M19 17.5v4M17 19.5h4"/>',
    "target": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 12.5l9 5 9-5"/><path d="M3 16.5l9 5 9-5"/>',
    "crown": '<path d="M3.5 8l4.5 4 4-7 4 7 4.5-4-2 11h-13z"/><path d="M5.5 21h13"/>',
    "rocket": '<path d="M12 15.5l-3.5-3.5C10 7 13.5 3.5 20.5 3.5c0 7-3.5 10.5-8.5 12z"/><path d="M8.5 12H5l2.5-3.5H11"/><path d="M12 15.5V19l3.5-2.5V13"/><path d="M6 15.5c-1.5 1-2 3.5-2 4.5 1 0 3.5-.5 4.5-2"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "anchor": '<circle cx="12" cy="5" r="2"/><path d="M12 7v14"/><path d="M8.5 11h7"/><path d="M4.5 13.5a7.5 7.5 0 0 0 15 0"/>',
    "bolt": '<path d="M13 2.5L4.5 13.5H12l-1 8 8.5-11H12z"/>',
    "flame": '<path d="M12 21.5c3.9 0 6.5-2.7 6.5-6.3 0-3.8-3-6.2-4-9.7-2 1.5-3 3.6-3 5.5-1-.7-1.7-1.8-2-3-1.8 1.9-4 4.4-4 7.2 0 3.6 2.6 6.3 6.5 6.3z"/>',
    "trend": '<path d="M3 17.5l6-6 4 4 8-8"/><path d="M15 7.5h6v6"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17"/><path d="M8 3v4M16 3v4"/>',
    "shield": '<path d="M12 21.5s7.5-3.5 7.5-9.5V5.5L12 2.5l-7.5 3V12c0 6 7.5 9.5 7.5 9.5z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "flag": '<path d="M5 21.5V3.5"/><path d="M5 4.5h12l-2.5 4 2.5 4H5"/>',
    "medal": '<path d="M7.5 2.5l3 6M16.5 2.5l-3 6"/><circle cx="12" cy="14.5" r="6"/><path d="M12 12v5"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="10.5" rx="2"/><path d="M8 10.5V7a4 4 0 0 1 8 0v3.5"/>',
    "mountain": '<path d="M2.5 20l7-12.5 4.5 8 2.5-4 5 8.5z"/>',
    "repeat": '<path d="M17 2.5l3 3-3 3"/><path d="M4 11.5v-2a4 4 0 0 1 4-4h12"/><path d="M7 21.5l-3-3 3-3"/><path d="M20 12.5v2a4 4 0 0 1-4 4H4"/>',
    "sunrise": '<path d="M12 2.5v5"/><path d="M8.5 5L12 2.5 15.5 5"/><path d="M4.6 11.6l1.4 1.4M18 13l1.4-1.4M2.5 18h2M19.5 18h2"/><path d="M7.5 18a4.5 4.5 0 0 1 9 0"/><path d="M2.5 21.5h19"/>',
    "moon": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
    "coffee": '<path d="M4 9h12v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/><path d="M16 10h1.5a2.5 2.5 0 0 1 0 5H16"/><path d="M8 2.5v3M12 2.5v3"/>',
    "grid": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
}


def svg_markup(name: str, color: str) -> str:
    body = ICONS.get(name, ICONS["info"])
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" {_S} color="{color}">{body}</svg>'.replace(
        "currentColor", color
    )


@lru_cache(maxsize=512)
def pixmap(name: str, color: str, size: int, dpr: float = 0.0) -> QPixmap:
    if dpr <= 0:
        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
    renderer = QSvgRenderer(QByteArray(svg_markup(name, color).encode()))
    px = QPixmap(round(size * dpr), round(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, px.width(), px.height()))
    painter.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, color: str | QColor, size: int = 20, disabled_color: str | QColor | None = None) -> QIcon:
    c = QColor(color).name()  # SVG colours must be #RRGGBB
    result = QIcon()
    result.addPixmap(pixmap(name, c, size), QIcon.Mode.Normal)
    if disabled_color is not None:
        d = QColor(disabled_color).name()
        result.addPixmap(pixmap(name, d, size), QIcon.Mode.Disabled)
    return result


def icon_size(size: int) -> QSize:
    return QSize(size, size)


APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{c1}"/>
      <stop offset="1" stop-color="{c2}"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#g)"/>
  <circle cx="128" cy="128" r="70" fill="none" stroke="#ffffff" stroke-opacity="0.25" stroke-width="20"/>
  <path d="M128 58 A70 70 0 1 1 58 128" fill="none" stroke="#ffffff" stroke-width="20" stroke-linecap="round"/>
  <circle cx="128" cy="128" r="14" fill="#ffffff"/>
</svg>"""


def app_icon(accent: str = "#8b5cf6") -> QIcon:
    base = QColor(accent)
    svg = APP_ICON_SVG.format(c1=base.lighter(118).name(), c2=base.darker(125).name())
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for size in (16, 22, 24, 32, 48, 64, 128, 256):
        px = QPixmap(size, size)
        px.fill(Qt.GlobalColor.transparent)
        painter = QPainter(px)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        result.addPixmap(px)
    return result
