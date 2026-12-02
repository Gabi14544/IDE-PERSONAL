"""Small theme-aware navigation and file icons, rendered once per color."""
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from core.docker import has_docker_icon

ASSETS = Path(__file__).resolve().parents[1] / "assets"
OUTLINES = {
    "folder": '<path d="M3 6h6l2 3h10v11H3z"/>',
    "file": '<path d="M5 3h8l6 6v12H5z M13 3v6h6"/>',
    "terminal": '<rect x="2" y="3" width="20" height="18" rx="3"/><path d="m6 8 4 4-4 4m7 0h5"/>',
    "sidebar": '<rect x="2" y="3" width="20" height="18" rx="3"/><path d="M9 3v18"/>',
}


@lru_cache(maxsize=96)
def icon(name, color):
    if name == "docker":
        return QIcon(str(ASSETS / "docker.svg"))
    if name == "python":
        svg = (ASSETS / "python.svg").read_text().replace("<path ", f'<path fill="{color}" ')
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
               f'stroke="{color}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
               f'{OUTLINES[name]}</svg>')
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
    if has_docker_icon(path):
        return icon("docker", color)
    return icon("python" if path.suffix == ".py" else "file", color)
