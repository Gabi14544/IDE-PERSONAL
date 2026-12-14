"""Small theme-aware navigation and file icons, rendered once per color."""
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from core.docker import has_docker_icon
from core.yaml_support import YAML_SUFFIXES

ASSETS = Path(__file__).resolve().parents[1] / "assets"
OUTLINES = {
    "book": '<path d="M6 3h13v18H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3ZM3 18a3 3 0 0 1 3-3h13M8 7h6"/>',
    "actions": '<circle cx="5" cy="6" r="3"/><circle cx="19" cy="6" r="3"/><circle cx="19" cy="18" r="3"/><path d="M8 6h8M5 9v5q0 4 4 4h7"/>',
    "brand": '<path fill="currentColor" opacity=".65" d="M11 21Q0 20 1 5Q13 7 11 21Z"/><path fill="currentColor" d="M14 21Q12 5 23 2Q24 18 14 21Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5"/>',
    "moon": '<path d="M21 13.3A9 9 0 1 1 10.7 3 7.5 7.5 0 0 0 21 13.3Z"/>',
    "code": '<path d="M7 7l-5 5 5 5m10-10 5 5-5 5M14 3l-4 18"/>',
    "branch": '<circle cx="6" cy="18" r="3"/><circle cx="18" cy="6" r="3"/><path d="M6 2v13m12-6q0 7-9 8"/>',
    "cloud": '<path d="M7 18a5 5 0 0 1-1-10 6.5 6.5 0 0 1 12.5 2A4 4 0 0 1 18 18z"/>',
    "box": '<path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5"/>',
    "refresh": '<path d="M3 11a9 9 0 0 1 15-5l3 3m0-6v6h-6m6 4a9 9 0 0 1-15 5l-3-3m0 6v-6h6"/>',
    "compare": '<path d="M6 3v12q0 3 3 3h3m-3-3 3 3-3 3m9 0V9q0-3-3-3h-3m3-3-3 3 3 3"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M10 2h4l1 3 3 1 2-.5 2 4-2 2v2l2 2-2 4-3-1-2 1-1 3h-4l-1-3-2-1-3 1-2-4 2-2v-2l-2-2 2-4 3 1 2-1Z"/>',
    "folder": '<path d="M3 6h6l2 3h10v11H3z"/>',
    "file": '<path d="M5 3h8l6 6v12H5z M13 3v6h6"/>',
    "terminal": '<rect x="2" y="3" width="20" height="18" rx="3"/><path d="m6 8 4 4-4 4m7 0h5"/>',
    "sidebar": '<rect x="2" y="3" width="20" height="18" rx="3"/><path d="M9 3v18"/>',
}


@lru_cache(maxsize=96)
def icon(name, color):
    if name == "yaml":
        return QIcon(str(ASSETS / "yaml.svg"))
    if name == "docker":
        return QIcon(str(ASSETS / "docker.svg"))
    if name == "python":
        return QIcon(str(ASSETS / "python-color.svg"))
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
               f'stroke="{color}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
               f'{OUTLINES[name].replace("currentColor", color)}</svg>')
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def file_icon(path, color, directory=False):
    if directory:
        return icon("folder", color)
    if path.suffix.lower() in YAML_SUFFIXES:
        return icon("yaml", "")
    if has_docker_icon(path):
        return icon("docker", color)
    return icon("python" if path.suffix == ".py" else "file", color)
