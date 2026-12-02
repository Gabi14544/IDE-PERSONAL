"""Live Markdown preview for the active editor, using Qt's native renderer."""

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QPalette, QTextDocument
from PyQt6.QtWidgets import QSplitter, QTextEdit, QToolButton


class MarkdownWorkspace(QSplitter):
    def __init__(self, tabs):
        super().__init__(Qt.Orientation.Horizontal)
        self.addWidget(tabs)
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Vista previa de Markdown")
        self.preview.setMinimumSize(0, 0)
        self.addWidget(self.preview)
        self.setChildrenCollapsible(False)
        self.setHandleWidth(6)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 1)
        self.preview.hide()

        self.toggle = QToolButton(tabs)
        self.toggle.setText("Vista previa")
        self.toggle.setCheckable(True)
        self.toggle.setShortcut("Ctrl+Shift+M")
        self.toggle.setToolTip("Mostrar u ocultar la vista previa de Markdown (Ctrl+Shift+M)")
        tabs.setCornerWidget(self.toggle)
        self.toggle.hide()

        self.editor = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.render)
        tabs.active_editor_changed.connect(self.set_editor)
        self.toggle.toggled.connect(self.update_preview)

    def set_editor(self, editor):
        self.timer.stop()
        if self.editor is not None:
            self.editor.textChanged.disconnect(self.schedule_render)
        self.editor = editor if editor and Path(editor.filepath).suffix.lower() in (".md", ".markdown") else None
        self.toggle.setVisible(self.editor is not None)
        if self.editor is not None:
            self.editor.textChanged.connect(self.schedule_render)
        self.update_preview()

    def update_preview(self):
        enabled = self.editor is not None and self.toggle.isChecked()
        self.preview.setVisible(enabled)
        if enabled:
            self.render()
        else:
            self.timer.stop()

    def schedule_render(self):
        if self.toggle.isChecked():
            self.timer.start()

    def render(self):
        if self.editor is None or self.preview.isHidden():
            return
        bar = self.preview.verticalScrollBar()
        doc = self.preview.document()
        url = QUrl.fromLocalFile(self.editor.filepath)
        offset = bar.value()
        if doc.baseUrl() != url:
            # A new base URL also needs a fresh cache for relative image names.
            previous = doc if doc.parent() is self else None
            doc = QTextDocument(self)
            doc.setDefaultFont(self.preview.font())
            doc.setBaseUrl(url)
            doc.setDocumentMargin(18)
            self.preview.setDocument(doc)
            if previous is not None:
                previous.deleteLater()
            offset = 0
        doc.setMarkdown(self.editor.text())
        bar.setValue(offset)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        orientation = Qt.Orientation.Horizontal if self.width() >= 760 else Qt.Orientation.Vertical
        if self.orientation() != orientation:
            self.setOrientation(orientation)

    def apply_theme(self, theme):
        self.preview.setStyleSheet(
            f"QTextEdit {{ background: {theme['card_bg']}; color: {theme['text']}; "
            f"border: 1px solid {theme['card_border']}; border-radius: 7px; }}"
        )
        palette = self.preview.palette()
        palette.setColor(QPalette.ColorRole.Link, QColor(theme["accent"]))
        self.preview.setPalette(palette)
        self.toggle.setStyleSheet(
            f"QToolButton:checked {{ background: {theme['editor_selection']}; color: {theme['text']}; }}"
        )
