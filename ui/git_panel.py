"""Pulso: branch browser, graphical history, inspector and working tree."""

from pathlib import Path

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.git_manager import Branch
from ui.workspace_card import WorkspaceCard
from ui.workspace_icons import file_icon, icon

DATA = Qt.ItemDataRole.UserRole


def column(parent, margin=0):
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(5)
    return layout


def tree(*headers):
    view = QTreeWidget()
    view.setColumnCount(max(1, len(headers)))
    view.setRootIsDecorated(False)
    view.setUniformRowHeights(True)
    view.setTextElideMode(Qt.TextElideMode.ElideRight)
    view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    view.header().setStretchLastSection(False)
    view.header().setMinimumSectionSize(26)
    view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    if headers:
        view.setHeaderLabels(headers)
    else:
        view.setHeaderHidden(True)
    return view


def label(name):
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    return widget


class GraphDelegate(QStyledItemDelegate):
    """Draw a commit node and its actual parent edges in the graph column."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        commit = index.data(DATA)
        rect = option.rect
        painter.save()
        painter.setClipRect(rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = rect.y() + rect.height() / 2
        bottom = rect.y() + rect.height()

        def point(lane, y):
            return QPointF(rect.left() + 14 + lane * 19, y)

        def pen(lane):
            return QPen(self.panel.color(lane), 2.2)

        for lane in commit.incoming:
            painter.setPen(pen(lane))
            painter.drawLine(point(lane, rect.top()), point(lane, middle))
        for start, end in commit.outgoing:
            path = QPainterPath(point(start, middle))
            y = (middle + bottom) / 2
            path.cubicTo(point(start, y), point(end, y), point(end, bottom))
            painter.setPen(pen(max(start, end)))
            painter.drawPath(path)
        painter.setPen(pen(commit.lane))
        painter.setBrush(
            self.panel.color(commit.lane)
            if index.siblingAtColumn(1).data()
            else QColor(self.panel.theme["card_bg"])
        )
        painter.drawEllipse(point(commit.lane, middle), 4.3, 4.3)
        painter.restore()


class GitPanel(WorkspaceCard):
    close_requested = pyqtSignal()
    github_requested = pyqtSignal()
    branch_changed = pyqtSignal(str)

    def __init__(self, manager, editors, theme):
        super().__init__()
        self.git = manager
        self.editors = editors
        self.theme = theme
        self.refs = []
        self.commits = []
        self.changes = []
        self.headers = {}
        self.selected = None
        self.expanded = False
        self.icons = {}
        self.setObjectName("gitPanel")
        layout = column(self)
        layout.setContentsMargins(13, 7, 13, 12)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.title = label("islandHeaderTitle")
        self.title.setText("Git")
        self.title.setContentsMargins(5, 0, 6, 0)
        bar.addWidget(self.title)

        def button(text, action, glyph=None, name=""):
            btn = QPushButton(text)
            btn.setObjectName(name)
            btn.clicked.connect(action)
            if glyph:
                self.icons[btn] = glyph
            bar.addWidget(btn)
            return btn

        self.log_button = button("Historial", lambda: self.page(0), "branch", "activity")
        self.changes_button = button("Cambios", lambda: self.page(1), name="activity")
        for btn in (self.log_button, self.changes_button):
            btn.setCheckable(True)
        bar.addStretch()
        self.github_button = button("Push", self.github_requested.emit, "cloud")
        self.github_button.setToolTip("Elegir cuenta y destino en GitHub")
        self.compare_button = button("Comparar", self.compare, "compare")
        self.create_button = button("Nueva rama", self.create, "branch", "primary")
        button("", self.refresh_all, "refresh").setToolTip("Actualizar los datos locales de Git")
        self.expand_button = button("⤢", self.expand)
        self.expand_button.setToolTip("Ampliar o restaurar el historial")
        button("×", self.close_requested.emit).setToolTip("Ocultar Git")

        self.message = label("gitMessage")
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)
        self.panes = QSplitter()
        self.panes.setChildrenCollapsible(False)
        self.panes.setHandleWidth(2)
        layout.addWidget(self.panes, 1)
        self.left = QWidget()
        branches = column(self.left, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar rama…")
        self.search.textChanged.connect(self.render_branches)
        branches.addWidget(self.search)
        self.branches = tree("", "")
        self.branches.setHeaderHidden(True)
        self.branches.setColumnWidth(1, 55)
        self.branches.setIndentation(12)
        self.branches.setRootIsDecorated(True)
        self.branches.setExpandsOnDoubleClick(False)
        self.branches.itemClicked.connect(self.choose)
        self.branches.itemActivated.connect(self.activate_branch)
        self.branches.setToolTip("Seleccioná para inspeccionar. Doble clic para cambiar de rama.")
        branches.addWidget(self.branches)
        self.panes.addWidget(self.left)

        self.history = tree("Grafo", "Rama", "Mensaje", "Autor", "Hash", "Fecha")
        self.history.setObjectName("history")
        self.history.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.history.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for i, width in enumerate([74, 118, 260, 110, 75, 64]):
            self.history.setColumnWidth(i, width)
        self.history.setItemDelegateForColumn(0, GraphDelegate(self))
        self.history.currentItemChanged.connect(self.inspect)
        self.panes.addWidget(self.history)

        self.pages = QStackedWidget()
        self.panes.addWidget(self.pages)
        inspector = QWidget()
        info = column(inspector, 6)
        self.summary = label("commitSummary")
        self.summary.setWordWrap(True)
        self.summary.setMaximumHeight(104)
        info.addWidget(self.summary)
        self.stats = label("gitStats")
        info.addWidget(self.stats)
        self.files = tree()
        self.files.itemActivated.connect(self.show_file)
        info.addWidget(self.files)
        self.pages.addWidget(inspector)
        working = QWidget()
        work = column(working, 5)
        self.status = tree("Archivo", "Índice", "Local")
        self.status.setColumnWidth(1, 54)
        self.status.setColumnWidth(2, 50)
        self.status.setToolTip("Doble clic para ver diferencias. Elegí Índice para ver las preparadas.")
        self.status.itemActivated.connect(self.show_change)
        self.status.currentItemChanged.connect(self.update_actions)
        work.addWidget(self.status)
        actions = QHBoxLayout()
        work.addLayout(actions)
        self.stage = QPushButton("Preparar")
        self.unstage = QPushButton("Quitar")
        self.unstage.setToolTip("Quitar del índice sin borrar el archivo de trabajo")
        self.commit_button = QPushButton("Commit")
        self.commit_button.setObjectName("primary")
        for btn, action in (
            (self.stage, self.add),
            (self.unstage, self.remove),
            (self.commit_button, self.commit),
        ):
            actions.addWidget(btn)
            btn.clicked.connect(action)
        self.pages.addWidget(working)
        for i, width in enumerate((155, 290, 265)):
            self.panes.widget(i).setMinimumWidth(width)
            self.panes.setStretchFactor(i, int(i == 1))
        self.panes.setSizes([236, 790, 290])
        self.setMinimumHeight(225)
        self.page(0)
        self.git.changed.connect(self.refresh_all)
        self.git.failed.connect(self.error)
        self.git.busy_changed.connect(self.setDisabled)
        self.git.switched.connect(self.editors.reload_project)
        self.apply_theme(theme)

    def page(self, index):
        self.pages.setCurrentIndex(index)
        self.log_button.setChecked(index == 0)
        self.changes_button.setChecked(index == 1)
        if self.expanded:
            self.expand()

    def expand(self):
        self.expanded = not self.expanded
        self.left.setVisible(not self.expanded)
        self.pages.setVisible(not self.expanded)

    def error(self, message):
        self.message.setToolTip(message)
        self.message.setText(message[:220])
        self.message.show()

    def reset(self):
        self.search.clear()
        self.refs = []
        self.commits = []
        self.selected = None
        self.headers = {}
        self.changes = []
        self.branches.clear()
        self.history.clear()
        self.files.clear()
        self.status.clear()
        self.summary.clear()
        self.stats.clear()
        self.branch_changed.emit("Git")
        self.changes_button.setText("Cambios")
        self.update_actions()

    def refresh_all(self):
        self.message.hide()
        if not self.git.is_repo():
            self.reset()
            self.error("La carpeta abierta no pertenece a un repositorio Git.")
            return
        self.git.status(self.on_status)
        self.git.branches(self.on_refs)
        self.git.history(self.on_history)

    def on_refs(self, refs):
        self.refs = refs
        self.render_branches()
        self.update_ref_labels()
        self.update_actions()

    def on_status(self, headers, changes):
        self.headers, self.changes = headers, changes
        current = self.git.current_branch
        if current == "(detached)":
            current = "HEAD · " + headers["branch.oid"][:7]
        tracking = headers.get("branch.ab", "").replace("+", "↑").replace("-", "↓")
        self.branch_changed.emit((current or "Git") + ("   " + tracking if tracking else ""))
        self.changes_button.setText(f"Cambios   {len(changes)}")
        self.status.clear()
        for change in changes:
            row = QTreeWidgetItem([change.path, change.index, change.worktree])
            row.setData(0, DATA, change)
            row.setToolTip(0, change.path)
            row.setIcon(0, file_icon(Path(change.path), self.theme["text"]))
            self.status.addTopLevelItem(row)
        self.status.setCurrentItem(self.status.topLevelItem(0))
        self.render_branches()
        self.update_actions()

    def update_actions(self):
        item = self.status.currentItem()
        change = item.data(0, DATA) if item else None
        self.stage.setEnabled(bool(change and change.worktree != "."))
        self.unstage.setEnabled(bool(change and change.index != "."))
        self.commit_button.setEnabled(any(c.index != "." for c in self.changes))
        self.compare_button.setEnabled(bool(self.refs and self.commits))
        self.create_button.setEnabled(
            bool(self.headers and self.headers.get("branch.oid") != "(initial)")
        )

    def render_branches(self):
        query = self.search.text().casefold()
        tree_view = self.branches
        opened = {
            tree_view.topLevelItem(i).text(0): tree_view.topLevelItem(i).isExpanded()
            for i in range(tree_view.topLevelItemCount())
        }
        tree_view.clear()
        current = self.git.current_branch
        refs = self.refs.copy()
        if self.headers.get("branch.oid") == "(initial)":
            refs.insert(0, Branch(current, ""))
        for remote, title in ((False, "Locales"), (True, "Remotas")):
            matches = [b for b in refs if b.remote == remote and query in b.name.casefold()]
            group = QTreeWidgetItem([title, str(len(matches))])
            tree_view.addTopLevelItem(group)
            for branch in matches:
                active = not remote and branch.name == current
                row = QTreeWidgetItem([branch.name, "Activa" if active else ""])
                row.setData(0, DATA, branch)
                row.setToolTip(0, branch.name)
                row.setIcon(
                    0,
                    icon(
                        "cloud" if remote else "branch", self.theme["accent" if active else "text_muted"]
                    ),
                )
                group.addChild(row)
                if active:
                    tree_view.setCurrentItem(row)
            group.setExpanded(bool(query) or opened.get(title, True))

    def choose(self, item):
        branch = item.data(0, DATA)
        if not branch:
            item.setExpanded(not item.isExpanded())
            return
        for i, commit in enumerate(self.commits):
            if commit.oid == branch.oid:
                self.history.setCurrentItem(self.history.topLevelItem(i))
                break
        self.page(0)

    def activate_branch(self, item):
        branch = item.data(0, DATA)
        if not branch or (not branch.remote and branch.name == self.git.current_branch):
            return
        if branch.remote:
            local = branch.name.partition("/")[2]
            if any(b.name == local and not b.remote for b in self.refs):
                self.compare_ref(branch)
                return
            args = ["switch", "--no-overwrite-ignore", "--track", "-c", local, branch.ref]
            prompt = f"¿Crear {local} desde {branch.name} y cambiar a esa rama?"
        else:
            args = ["switch", "--no-overwrite-ignore", "--no-guess", "--", branch.name]
            prompt = f"¿Cambiar a la rama {branch.name}?"
        if not self.can_switch():
            return
        if self.changes:
            prompt += "\nHay cambios locales. Git impedirá el cambio si hay conflictos."
        if (
            QMessageBox.question(
                self, "Cambiar rama", prompt, defaultButton=QMessageBox.StandardButton.No
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.git.write(args, switch=True)
        else:
            self.render_branches()

    def can_switch(self):
        if not self.editors.has_unsaved_changes():
            return True
        self.render_branches()
        self.error("Hay cambios sin guardar. Guardá o cerrá los archivos antes de cambiar de rama.")
        return False

    def create(self):
        if not self.can_switch():
            return
        name, ok = QInputDialog.getText(
            self, "Crear y cambiar de rama", "Nombre de la nueva rama desde HEAD"
        )
        if ok and name.strip():
            self.git.write(["switch", "-c", name.strip()], switch=True)

    def compare(self):
        choices = {("Remota" if b.remote else "Local") + " · " + b.name: b for b in self.refs}
        choice, ok = QInputDialog.getItem(self, "Comparar", "Comparar HEAD con", list(choices), 0, False)
        if ok:
            self.compare_ref(choices[choice])

    def compare_ref(self, branch):
        self.diff(
            "HEAD → " + branch.name, ["diff", "--no-ext-diff", "--no-textconv", "HEAD", branch.ref, "--"]
        )

    def color(self, lane):
        return QColor(self.theme[("accent", "green", "yellow", "blue", "red")[lane % 5]])

    def on_history(self, commits):
        self.commits = commits
        self.render_history()
        self.update_actions()

    def update_ref_labels(self):
        refs = {}
        for branch in self.refs:
            refs.setdefault(branch.oid, []).append(branch.name)
        for i, commit in enumerate(self.commits):
            row = self.history.topLevelItem(i)
            names = refs.get(commit.oid, [])
            row.setText(1, ", ".join(names))
            row.setToolTip(1, row.text(1))
            row.setIcon(1, icon("branch", self.color(commit.lane).name()) if names else QIcon())

    def render_history(self):
        selected = self.selected
        self.history.clear()
        target = 0
        for i, commit in enumerate(self.commits):
            row = QTreeWidgetItem(["", "", commit.subject, commit.author, commit.oid[:7], commit.age])
            row.setData(0, DATA, commit)
            for col in range(1, 6):
                row.setToolTip(col, row.text(col))
            row.setForeground(1, self.color(commit.lane))
            row.setForeground(4, self.color(commit.lane))
            self.history.addTopLevelItem(row)
            if selected == commit.oid:
                target = i
        self.history.setCurrentItem(self.history.topLevelItem(target))
        self.update_ref_labels()
        lanes = max((c.lane for c in self.commits), default=0)
        self.history.setColumnWidth(0, max(70, 35 + 19 * lanes))
        if not self.commits:
            self.summary.setText("Sin commits")
            self.stats.clear()
            self.files.clear()

    def inspect(self, row):
        if not row:
            self.selected = None
            return
        c = row.data(0, DATA)
        self.selected = c.oid
        self.summary.setText(f"{c.oid[:7]}    ·    {c.age}\n{c.subject}\n{c.author}")
        self.summary.setToolTip(self.summary.text())
        self.stats.clear()
        self.files.clear()
        self.git.files(c.oid, lambda data: self.render_files(c.oid, data))

    def render_files(self, oid, data):
        if oid != self.selected:
            return
        added = removed = 0
        self.files.clear()
        for line in data.split("\0"):
            if not line:
                continue
            plus, minus, path = line.split("\t", 2)
            added += int(plus) if plus.isdigit() else 0
            removed += int(minus) if minus.isdigit() else 0
            item = QTreeWidgetItem([Path(path).name])
            item.setIcon(0, file_icon(Path(path), self.theme["text"]))
            item.setData(0, DATA, path)
            item.setToolTip(0, f"{path}  +{plus}  −{minus}")
            self.files.addTopLevelItem(item)
        self.stats.setText(f"{self.files.topLevelItemCount()} archivos       +{added}    −{removed}")

    def show_file(self, item):
        path = item.data(0, DATA)
        self.diff(
            path,
            [
                "show",
                "--first-parent",
                "--format=",
                "--no-ext-diff",
                "--no-textconv",
                self.selected,
                "--",
                path,
            ],
        )

    def show_change(self, item, col):
        change = item.data(0, DATA)
        if change.worktree == "?":
            self.error("Archivo nuevo sin seguimiento. Preparalo para ver su diferencia.")
            return
        cached = change.worktree == "." or (col == 1 and change.index != ".")
        self.diff(
            change.path,
            [
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                *(["--cached"] if cached else []),
                "--",
                change.path,
            ],
        )

    def diff(self, title, args):
        def show(text):
            dialog = QDialog(self)
            dialog.setWindowTitle(title)
            dialog.resize(820, 485)
            view = QPlainTextEdit()
            view.setReadOnly(True)
            view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            view.setStyleSheet("font-family: 'IBM Plex Mono';")
            view.setPlainText(text or "Sin diferencias.")
            column(dialog, 12).addWidget(view)
            dialog.exec()
            dialog.deleteLater()

        self.git.read("diff", args, show)

    def add(self):
        path = self.status.currentItem().data(0, DATA).path
        self.git.write(["add", "--", path])

    def remove(self):
        path = self.status.currentItem().data(0, DATA).path
        args = (
            ["rm", "--cached"]
            if self.headers.get("branch.oid") == "(initial)"
            else ["restore", "--staged"]
        )
        self.git.write([*args, "--", path])

    def commit(self):
        message, ok = QInputDialog.getText(self, "Commit", "Mensaje para todos los cambios preparados")
        if ok and message.strip():
            self.git.write(["commit", "-m", message.strip()])

    def apply_theme(self, theme):
        self.theme = theme
        self.set_surface(theme["card_bg"], theme["card_border"], theme["is_dark"])
        for btn, glyph in self.icons.items():
            btn.setIcon(
                icon(
                    glyph, theme.get("run_fg", "white") if btn == self.create_button else theme["accent"]
                )
            )
        self.setStyleSheet(f"""
            QTreeWidget {{ background: {theme["card_bg"]}; color: {theme["text"]};
                border: none; outline: none; font-size: 12px; }}
            QTreeWidget::item {{ padding: 6px 3px; }}
            QTreeWidget#history::item {{ padding: 7px 3px; }}
            QTreeWidget::item:hover {{ background: {theme["surface_hover"]}; }}
            QTreeWidget::item:selected {{ color: {theme["accent"]}; background: {theme["editor_selection"]}; }}
            QTreeWidget#history::item:selected {{ color: {theme["text"]}; }}
            QHeaderView::section {{ background: {theme["surface"]}; color: {theme["text_muted"]};
                border: none; font-size: 11px; padding: 6px; }}
            QSplitter::handle {{ background: {theme["card_border"]}; }}
            QLabel#commitSummary {{ color: {theme["accent"]}; background: {theme["editor_selection"]};
                border-radius: 10px; padding: 10px; font-weight: 600; }}
            QLabel#gitMessage {{ color: {theme["red"]}; font-size: 12px; }}
            QLabel#gitStats {{ font-weight: 600; font-size: 12px; padding: 3px; }}
        """)
        self.render_branches()
        for i, commit in enumerate(self.commits):
            row = self.history.topLevelItem(i)
            row.setForeground(1, self.color(commit.lane))
            row.setForeground(4, self.color(commit.lane))
            if row.text(1):
                row.setIcon(1, icon("branch", self.color(commit.lane).name()))
        for view in (self.files, self.status):
            for i in range(view.topLevelItemCount()):
                item = view.topLevelItem(i)
                item.setIcon(0, file_icon(Path(item.text(0)), theme["text"]))
        self.history.viewport().update()
