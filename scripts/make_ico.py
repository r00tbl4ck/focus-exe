"""Render assets/focus-exe.svg to assets/focus-exe.ico (used for the Windows build)."""

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    renderer = QSvgRenderer(QByteArray((ROOT / "assets" / "focus-exe.svg").read_bytes()))
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, 256, 256))
    painter.end()
    out = ROOT / "assets" / "focus-exe.ico"
    if not image.save(str(out), "ICO"):
        image.save(str(ROOT / "assets" / "focus-exe.png"), "PNG")
        print("ICO writer unavailable; saved PNG instead", file=sys.stderr)
        return 1
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
