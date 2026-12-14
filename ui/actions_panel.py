"""Local GitHub Actions workflow browser. Never executes a workflow."""

import re
from pathlib import Path

import yaml
from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.yaml_support import is_workflow, job_columns, workflow
from ui.workspace_card import WorkspaceCard
from ui.workspace_icons import icon

DATA = Qt.ItemDataRole.UserRole
TEMPLATE = """name: Nuevo workflow
on: workflow_dispatch

jobs:
  prueba:
    runs-on: ubuntu-latest
    steps:
      - name: Saludo
        run: echo "Hola desde PyMint"
"""


def plain(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class JobGraph(QWidget):
    """Rows in a column can run in parallel. Each arrow is a needs dependency."""

    selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.buttons = {}
        self.jobs = {}
        self.theme = {}

    def populate(self, jobs, selected):
        for btn in self.buttons.values():
            btn.hide()
            btn.deleteLater()
        self.buttons.clear()
        self.jobs = jobs
        columns = job_columns(jobs)
        rows = max(map(len, columns), default=1)
        self.setFixedSize(max(1, len(columns)) * 208 - 20, rows * 87 + 8)
        for x, column in enumerate(columns):
            for y, key in enumerate(column):
                job = jobs[key]
                button = QPushButton(self)
                button.setObjectName("job")
                button.setCheckable(True)
                button.setChecked(key == selected)
                button.setToolTip(f"{job.name}\n{job.key} · {job.runner}")
                button.setGeometry(12 + x * 208, 14 + y * 87 + (rows - len(column)) * 43, 164, 66)
                title = button.fontMetrics().elidedText(job.name, Qt.TextElideMode.ElideRight, 126)
                step_count = len(job.steps)
                caption = (
                    f"{step_count} paso" + ("s" if step_count != 1 else "") if step_count else job.runner
                )
                caption = button.fontMetrics().elidedText(caption, Qt.TextElideMode.ElideMiddle, 130)
                button.setText((title + "\n" + caption).replace("&", "&&"))
                button.clicked.connect(lambda checked, k=key: self.selected.emit(k))
                self.buttons[key] = button
                button.show()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for key, job in self.jobs.items():
            target = self.buttons[key].geometry()
            for dep in job.needs:
                if dep not in self.buttons:
                    continue
                source = self.buttons[dep].geometry()
                if source.right() >= target.left():
                    continue  # Invalid cycle, reported in the problems list.
                start = QPointF(source.right(), source.center().y())
                end = QPointF(target.left(), target.center().y())
                color = QColor(self.theme["accent" if self.buttons[key].isChecked() else "text_muted"])
                painter.setPen(QPen(color, 1.8))
                path = QPainterPath(start)
                gap = end.x() - start.x()
                if gap > source.width():
                    # Pass above or below intervening columns without crossing a card.
                    lane = 6 if start.y() + end.y() <= self.height() else self.height() - 6
                    x1, x2 = start.x(), end.x()
                    path.cubicTo(x1 + 28, start.y(), x1 + 12, lane, x1 + 40, lane)
                    path.lineTo(x2 - 40, lane)
                    path.cubicTo(x2 - 12, lane, x2 - 28, end.y(), x2, end.y())
                else:
                    control = QPointF(gap / 2, 0)
                    path.cubicTo(start + control, end - control, end)
                painter.drawPath(path)
                painter.setBrush(color)
                painter.drawPolygon(QPolygonF([end, end - QPointF(6, 3), end - QPointF(6, -3)]))
                painter.setBrush(Qt.BrushStyle.NoBrush)


class ActionsPanel(WorkspaceCard):
    close_requested = pyqtSignal()

    def __init__(self, tabs, theme):
        super().__init__()
        self.tabs = tabs
        self.editor = None
        self.folder = None
        self.job = None
        self.jobs = {}
        self.setMinimumSize(740, 225)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 8, 17, 16)
        bar = QHBoxLayout()
        self.logo = QLabel()
        bar.addWidget(self.logo)
        title = plain("GitHub Actions")
        title.setObjectName("islandHeaderTitle")
        bar.addWidget(title)
        self.triggers = plain("")
        self.triggers.setObjectName("mutedLabel")
        self.triggers.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(self.triggers, 1)
        self.problems = QPushButton("Problemas")
        self.problems.setCheckable(True)
        self.problems.toggled.connect(self.toggle_problems)
        bar.addWidget(self.problems)
        create = QPushButton("+  Nuevo workflow")
        create.setObjectName("primary")
        create.clicked.connect(self.create)
        bar.addWidget(create)
        self.refresh_btn = QPushButton()
        self.refresh_btn.setToolTip("Actualizar la lista de workflows")
        self.refresh_btn.clicked.connect(lambda: self.refresh(self.folder.parent.parent))
        bar.addWidget(self.refresh_btn)
        close = QPushButton("×")
        close.setToolTip("Cerrar panel")
        close.clicked.connect(self.close_requested.emit)
        bar.addWidget(close)
        layout.addLayout(bar)
        panes = QSplitter()
        panes.setChildrenCollapsible(False)
        panes.setHandleWidth(2)
        layout.addWidget(panes, 1)
        self.files = QListWidget()
        self.files.setMinimumWidth(165)
        self.files.currentItemChanged.connect(self.open_item)
        self.files.itemClicked.connect(self.focus_item)
        panes.addWidget(self.files)
        self.pages = QStackedWidget()
        self.canvas = QScrollArea()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.graph = JobGraph()
        self.graph.selected.connect(self.inspect)
        self.canvas.setWidget(self.graph)
        self.graph.setAutoFillBackground(False)
        self.pages.addWidget(self.canvas)
        self.empty = plain("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.pages.addWidget(self.empty)
        self.errors = QListWidget()
        self.errors.setWordWrap(True)
        self.errors.itemClicked.connect(self.jump)
        self.errors.itemActivated.connect(self.jump)
        self.pages.addWidget(self.errors)
        panes.addWidget(self.pages)
        right = QWidget()
        right.setMinimumWidth(220)
        details = QVBoxLayout(right)
        details.setContentsMargins(10, 2, 0, 0)
        self.job_title = QPushButton()
        self.job_title.setObjectName("jobTitle")
        self.job_title.clicked.connect(self.go_to_job)
        self.job_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        details.addWidget(self.job_title)
        self.steps = QListWidget()
        self.steps.itemClicked.connect(self.jump)
        self.steps.itemActivated.connect(self.jump)
        details.addWidget(self.steps)
        panes.addWidget(right)
        panes.setStretchFactor(1, 1)
        panes.setSizes([235, 760, 294])
        self.apply_theme(theme)
        tabs.active_editor_changed.connect(self.follow)
        tabs.editor_closing.connect(self.on_close)

    def refresh(self, root):
        self.folder = Path(root).absolute() / ".github" / "workflows"
        self.files.blockSignals(True)
        self.files.clear()
        current = self.tabs.current_editor()
        selection = 0
        try:
            paths = sorted(self.folder.iterdir()) if self.folder.is_dir() else []
        except OSError as error:
            paths = []
            self.empty.setToolTip(str(error))
        for path in paths:
            if not is_workflow(path) or path.is_symlink() or not path.is_file():
                continue
            if current and path == Path(current.filepath):
                selection = self.files.count()
            item = QListWidgetItem(icon("yaml", ""), path.name)
            item.setData(DATA, str(path))
            self.files.addItem(item)
        self.files.blockSignals(False)
        if self.files.count():
            self.files.setCurrentRow(selection)
        else:
            self.bind(None)

    def on_close(self, editor):
        if editor is self.editor:
            self.files.setCurrentRow(-1)
            self.bind(None)

    def follow(self, editor):
        if not self.isVisible() or not editor or editor is self.editor:
            return
        path = Path(editor.filepath)
        if not editor.yaml or not is_workflow(path) or path.parent != self.folder:
            return
        self.files.blockSignals(True)
        matches = self.files.findItems(path.name, Qt.MatchFlag.MatchExactly)
        if matches:
            self.files.setCurrentItem(matches[0])
        else:
            item = QListWidgetItem(icon("yaml", ""), path.name)
            item.setData(DATA, str(path))
            self.files.addItem(item)
            self.files.setCurrentItem(item)
        self.files.blockSignals(False)
        self.bind(editor)

    def focus_item(self, item):
        if self.tabs.current_editor() is not self.editor:
            self.open_item(item)

    def open_item(self, item):
        if not item:
            return
        editor = self.tabs.open_file(item.data(DATA))
        if editor is not self.editor:
            self.bind(editor)
        else:
            self.render()

    def bind(self, editor):
        if self.editor and self.editor.yaml:
            self.editor.yaml.updated.disconnect(self.render)
        self.editor = editor
        self.job = None
        self.jobs = {}
        self.problems.setChecked(False)
        if editor and editor.yaml:
            editor.yaml.updated.connect(self.render)
        self.render()

    def render(self):
        if not self.isVisible():
            return
        previous_jobs = self.jobs
        self.jobs = {}
        self.errors.clear()
        self.triggers.clear()
        self.empty.setText("No hay workflows en .github/workflows.\nCreá uno con «Nuevo workflow».")
        if self.files.count():
            self.empty.setText("Elegí un workflow para visualizarlo.")
        if self.editor and self.editor.yaml:
            support = self.editor.yaml
            for problem in support.diagnostics:
                line = problem["line"]
                row = QListWidgetItem(f"Línea {line + 1}   ·   {problem['message']}")
                row.setData(DATA, line)
                row.setForeground(
                    QColor(self.graph.theme["red" if problem["severity"] == "error" else "yellow"])
                )
                self.errors.addItem(row)
            try:
                name, triggers, self.jobs = workflow(self.editor.text())
                text = "   ·   ".join(
                    filter(None, (name or Path(self.editor.filepath).name, ", ".join(triggers)))
                )
                self.triggers.setText(text)
                self.triggers.setToolTip(text)
                self.empty.setText("Agregá trabajos dentro de jobs: para visualizar el flujo.")
            except (yaml.YAMLError, RecursionError):
                self.empty.setText("Revisá la sintaxis del YAML para mostrar el diagrama.")
            if not support.server:
                self.triggers.setText("Validación local   ·   " + self.triggers.text())
                self.triggers.setToolTip("Instalá Node.js 20+ y ejecutá npm ci --prefix tools/actions")
        count = self.errors.count()
        self.problems.setText(f"Problemas   {count}")
        if not count:
            self.problems.setChecked(False)
        self.problems.setEnabled(bool(count))
        if self.job not in self.jobs:
            self.job = next(iter(self.jobs), None)
        if self.jobs != previous_jobs or self.job is None or not self.job_title.isVisible():
            self.graph.populate(self.jobs, self.job)
            self.inspect(self.job)
        else:
            self.graph.update()
        self.toggle_problems(self.problems.isChecked())

    def toggle_problems(self, checked):
        self.pages.setCurrentWidget(self.errors if checked else self.canvas if self.jobs else self.empty)

    def inspect(self, key):
        self.job = key
        self.steps.clear()
        self.job_title.setVisible(key is not None)
        if key is None:
            return
        for name, button in self.graph.buttons.items():
            button.setChecked(name == key)
        self.graph.update()
        job = self.jobs[key]
        labels = [
            self.job_title.fontMetrics().elidedText(s, Qt.TextElideMode.ElideMiddle, 189)
            for s in (key, job.runner)
            if s
        ]
        self.job_title.setText("\n".join(labels).replace("&", "&&"))
        self.job_title.setToolTip(f"Ir a la línea {job.line + 1} · {key} · {job.runner}")
        for number, (name, line) in enumerate(job.steps, 1):
            row = QListWidgetItem(f"{number:02}     {name.splitlines()[0]}")
            row.setData(DATA, line)
            row.setToolTip(name)
            self.steps.addItem(row)

    def go_to_job(self):
        self.navigate(self.jobs[self.job].line)

    def jump(self, item):
        self.navigate(item.data(DATA))

    def navigate(self, line):
        self.tabs.setCurrentWidget(self.editor)
        self.editor.setCursorPosition(line, 0)
        self.editor.ensureLineVisible(line)
        self.editor.setFocus()

    def create(self):
        name, ok = QInputDialog.getText(self, "Nuevo workflow", "Nombre del archivo", text="ci.yml")
        if not ok:
            return
        if not re.fullmatch(r"[\w.-]+\.ya?ml", name, re.IGNORECASE):
            QMessageBox.warning(self, "Workflow", "Usá un nombre de archivo .yml o .yaml sin carpetas.")
            return
        path = self.folder / name
        try:
            if self.folder.is_symlink() or self.folder.parent.is_symlink():
                raise OSError("La carpeta de workflows es un enlace simbólico.")
            self.folder.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(TEMPLATE)
        except OSError as error:
            QMessageBox.warning(self, "Workflow", str(error))
            return
        self.tabs.open_file(str(path))

    def apply_theme(self, t):
        self.graph.theme = t
        self.set_surface(t["card_bg"], t["card_border"], t["is_dark"])
        self.logo.setPixmap(icon("actions", t["accent"]).pixmap(19, 19))
        self.refresh_btn.setIcon(icon("refresh", t["accent"]))
        self.setStyleSheet(f"""
            QListWidget, QScrollArea, QWidget#qt_scrollarea_viewport {{ background: {t["card_bg"]}; border: none; }}
            QListWidget::item {{ padding: 8px 5px; border-radius: 7px; }}
            QListWidget::item:selected, QPushButton:checked {{
                background: {t["editor_selection"]}; color: {t["accent"]}; }}
            QSplitter::handle {{ background: {t["card_border"]}; }}
            QPushButton#job, QPushButton#jobTitle {{
                background: {t["surface"]}; color: {t["text"]}; font-size: 12px;
                border-radius: 11px; border: 1px solid {t["card_border"]}; padding: 9px; }}
            QPushButton#jobTitle {{ text-align: left; padding: 12px; }}
            QPushButton#job:checked, QPushButton#jobTitle {{
                background: {t["editor_selection"]}; color: {t["accent"]}; font-weight: bold; }}
            QPushButton#job:checked, QPushButton#job:hover {{ border: 1px solid {t["accent"]}; }}
        """)
        self.render()
