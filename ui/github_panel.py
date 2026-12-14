"""GitHub account, repositories and per-project publication in the workspace dock."""

import shutil
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.github import HTTPS, GitHubClient
from ui.git_panel import column, label, tree
from ui.workspace_card import WorkspaceCard
from ui.workspace_icons import ASSETS, icon


def button(text, callback, style=""):
    btn = QPushButton(text)
    btn.setObjectName(style)
    btn.clicked.connect(callback)
    return btn


def caption(text, style="mutedLabel"):
    result = label(style)
    result.setText(text)
    return result


def ask(parent, title, text):
    return (
        QMessageBox.question(
            parent,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        == QMessageBox.StandardButton.Yes
    )


class GitHubPanel(WorkspaceCard):
    close_requested = pyqtSignal()
    git_requested = pyqtSignal(int)
    folder_requested = pyqtSignal()

    def __init__(self, git, theme):
        super().__init__()
        self.git = git
        self.client = GitHubClient(git, self)
        self.setMinimumSize(825, 275)
        layout = column(self)
        layout.setContentsMargins(17, 8, 17, 16)
        bar = QHBoxLayout()
        self.logo = label("")
        bar.addWidget(self.logo)
        bar.addWidget(caption("GitHub", "islandHeaderTitle"))
        self.message = caption("")
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(self.message, 1)
        self.cancel_btn = button("Cancelar", self.cancel)
        bar.addWidget(self.cancel_btn)
        self.refresh_btn = button("", self.refresh)
        self.refresh_btn.setToolTip("Actualizar cuenta, repositorios y rama")
        bar.addWidget(self.refresh_btn)
        bar.addWidget(button("×", self.close_requested.emit))
        layout.addLayout(bar)

        panes = QSplitter()
        panes.setChildrenCollapsible(False)
        panes.setHandleWidth(1)
        layout.addWidget(panes, 1)
        left = QWidget()
        left.setMinimumWidth(224)
        account = column(left, 10)
        account.addWidget(caption("Cuenta · github.com"))
        self.user = caption("Sin sesión", "accountName")
        self.user.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        account.addWidget(self.user)
        self.sign_in = button("Iniciar sesión", self.start_login, "primary")
        self.switch = button("Cambiar de cuenta", self.switch_account, "secondary")
        self.terminal = button("Usar también en terminal", self.setup_terminal, "secondary")
        self.logout = button("Cerrar sesión", self.sign_out)
        for btn in (self.sign_in, self.switch, self.terminal):
            account.addWidget(btn)
        account.addStretch()
        account.addWidget(self.logout)
        panes.addWidget(left)

        self.center = QStackedWidget()
        self.center.setMinimumWidth(320)
        panes.addWidget(self.center)
        self.list_page = QWidget()
        middle = column(self.list_page, 9)
        search_bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar repositorios…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_repos)
        search_bar.addWidget(self.search, 1)
        self.create_btn = button("+  Nuevo repositorio", self.create, "secondary")
        search_bar.addWidget(self.create_btn)
        middle.addLayout(search_bar)
        self.repos = tree("Repositorio", "Visibilidad")
        self.repos.setColumnWidth(1, 110)
        self.repos.currentItemChanged.connect(self.update_controls)
        self.repos.itemDoubleClicked.connect(self.open_web)
        middle.addWidget(self.repos)
        actions = QHBoxLayout()
        self.more = button("Más", lambda: self.client.repositories(self.client.page + 1))
        self.web = button("Ver en GitHub", self.open_web)
        self.clone_btn = button("Clonar", self.clone)
        self.link_btn = button("Vincular", self.link, "secondary")
        actions.addWidget(self.more)
        actions.addStretch()
        for btn in (self.web, self.clone_btn, self.link_btn):
            actions.addWidget(btn)
        middle.addLayout(actions)
        self.center.addWidget(self.list_page)

        self.welcome = QWidget()
        intro = column(self.welcome, 15)
        intro.addStretch()
        self.intro = caption("Conectá tu cuenta de GitHub", "islandHeaderTitle")
        self.hint = caption("")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setMinimumHeight(38)
        self.code = caption("", "deviceCode")
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.browse = button("Abrir github.com/login/device", self.open_login, "secondary")
        self.intro.setWordWrap(True)
        self.intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        intro.addWidget(self.intro)
        intro.addWidget(self.hint)
        for widget in (self.code, self.browse):
            intro.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)
        intro.addStretch()
        self.center.addWidget(self.welcome)

        right = QWidget()
        right.setMinimumWidth(253)
        target = column(right, 10)
        project_bar = QHBoxLayout()
        self.project = button("", self.folder_requested.emit, "branchLink")
        self.project.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        project_bar.addWidget(self.project, 1)
        self.author = button("Autor…", self.author_identity)
        self.author.setToolTip("Usar tu cuenta de GitHub como autor de los commits de este proyecto")
        project_bar.addWidget(self.author)
        target.addLayout(project_bar)
        target.addWidget(caption("Rama local para el push"))
        self.branch = QComboBox()
        self.branch.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.branch.currentIndexChanged.connect(self.select_branch)
        target.addWidget(self.branch)
        target.addWidget(caption("Destino en GitHub"))
        self.remote = QComboBox()
        self.remote.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.remote.currentIndexChanged.connect(self.update_controls)
        target.addWidget(self.remote)
        self.detail = caption("")
        self.detail.setWordWrap(True)
        target.addWidget(self.detail)
        target.addStretch()
        publish = QHBoxLayout()
        self.commit_btn = button("Cambios y commit", lambda: self.git_requested.emit(1), "secondary")
        self.push_btn = button("Push", self.push, "primary")
        publish.addWidget(self.commit_btn)
        publish.addWidget(self.push_btn, 1)
        target.addLayout(publish)
        panes.addWidget(right)
        panes.setSizes([255, 660, 344])
        panes.setStretchFactor(1, 1)

        self.client.busy_changed.connect(self.update_controls)
        self.client.notice.connect(self.notice)
        self.client.device_code.connect(self.show_code)
        self.client.identity_changed.connect(self.update_controls)
        self.client.repositories_changed.connect(self.render_repos)
        self.client.project_changed.connect(self.render_project)
        self.client.destination.connect(self.select_destination)
        self.git.busy_changed.connect(self.update_controls)
        self.git.changed.connect(self.after_git)
        self.apply_theme(theme)
        self.show_code("")
        self.render_project()

    def notice(self, text, error=False):
        self.message.setText(text)
        self.message.setToolTip(text)
        self.message.setObjectName("error" if error else "mutedLabel")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)

    def after_git(self):
        if self.isVisible() and not self.client.busy:
            self.refresh()

    def refresh(self):
        if self.client.writing or self.git.busy:
            return
        self.client.cancel()
        self.notice("")
        self.show_code("")
        self.client.refresh_project(self.client.account)

    def cancel(self):
        self.client.cancel()
        self.notice("Operación cancelada.")

    def start_login(self):
        self.notice("Solicitando un código de un solo uso…")
        self.client.sign_in()

    def show_code(self, code):
        self.code.setText(code)
        self.code.setVisible(bool(code))
        self.browse.setVisible(bool(code))
        if code:
            self.notice("Esperando la autorización en GitHub…")
            self.intro.setText("Autorizá GitHub CLI en tu navegador")
            self.hint.setText("Ingresá este código solo en github.com/login/device.")
        elif not shutil.which("gh"):
            self.intro.setText("Instalá GitHub CLI 2.46 o posterior")
            self.hint.setText("En Linux Mint ejecutá sudo apt install gh y actualizá el panel.")
        else:
            self.intro.setText("Conectá tu cuenta de GitHub")
            self.hint.setText(
                "Autorizá GitHub CLI en el navegador una vez para usar tu cuenta en todos los proyectos. "
                "Sin un llavero disponible, GitHub CLI puede guardar la sesión en texto plano."
            )
        self.update_controls()

    def open_login(self):
        QDesktopServices.openUrl(QUrl("https://github.com/login/device"))

    def switch_account(self):
        def choose(names):
            if not names:
                self.notice("Usá «Agregar cuenta» para vincular otra cuenta.")
                return
            name, ok = QInputDialog.getItem(
                self, "Cambiar de cuenta", "Cuenta activa para GitHub CLI y PyMint", names, 0, False
            )
            if ok:
                self.client.switch(name)

        self.client.accounts(choose)

    def sign_out(self):
        if ask(
            self,
            "Cerrar sesión",
            f"¿Quitar la sesión de @{self.client.login} de GitHub CLI en este equipo? "
            "Afecta a todos los proyectos y a la terminal.",
        ):
            self.client.sign_out()

    def setup_terminal(self):
        if ask(
            self,
            "Git en la terminal",
            "¿Configurar GitHub CLI como gestor de credenciales HTTPS de github.com "
            "para tu usuario? Cambia la configuración global de Git, también fuera de PyMint.",
        ):
            self.client.setup_terminal()

    def author_identity(self):
        name = self.client.login
        if ask(
            self,
            "Autor de los commits",
            f"¿Usar {name} y {self.client.user_id}+{name}@users.noreply.github.com "
            f"en los próximos commits de {self.git.repo_dir}? Reemplaza el autor local de este repositorio.",
        ):
            self.client.set_author()

    def render_project(self):
        root = Path(self.git.repo_dir)
        self.project.setText(root.name.replace("&", "&&") + "  ⌄")
        self.project.setToolTip(f"Cambiar proyecto · {root}")
        self.branch.blockSignals(True)
        self.branch.clear()
        current = self.client.current_branch
        for name in self.client.branches:
            self.branch.addItem(name + ("  ·  activa" if name == current else ""), name)
        if not current:
            self.branch.insertItem(0, "Elegí una rama" if self.client.branches else "Sin commits")
        self.branch.setCurrentIndex(self.branch.findData(current) if current else 0)
        self.branch.blockSignals(False)
        self.remote.blockSignals(True)
        self.remote.clear()
        for remote, repo in self.client.remotes.items():
            self.remote.addItem(f"{remote}  ·  {repo or 'Destino no compatible'}", remote)
        preferred = self.client.branches.get(current, ("", ""))[1]
        choices = (preferred, "origin", *self.client.remotes)
        choice = next((name for name in choices if self.client.remotes.get(name)), None)
        if choice:
            self.remote.setCurrentIndex(self.remote.findData(choice))
        if self.remote.count() == 0:
            self.remote.addItem("Sin remoto")
        self.remote.blockSignals(False)
        self.update_controls()

    def select_destination(self, remote, branch):
        if branch in self.client.branches:
            self.branch.setCurrentIndex(self.branch.findData(branch))
        if remote in self.client.remotes:
            self.remote.setCurrentIndex(self.remote.findData(remote))

    def select_branch(self):
        upstream = self.client.branches.get(self.branch.currentData(), ("", ""))[1]
        if self.client.remotes.get(upstream):
            self.remote.setCurrentIndex(self.remote.findData(upstream))
        self.update_controls()

    def render_repos(self):
        self.repos.clear()
        self.search.clear()
        for name, private in self.client.repos:
            row = QTreeWidgetItem([name, "Privado" if private else "Público"])
            row.setIcon(0, icon("book", self.theme["accent"]))
            self.repos.addTopLevelItem(row)
        self.repos.setCurrentItem(self.repos.topLevelItem(0))
        self.repos.headerItem().setText(0, f"Repositorios   {len(self.client.repos)}")
        self.update_controls()

    def filter_repos(self, text):
        first = None
        for i in range(self.repos.topLevelItemCount()):
            item = self.repos.topLevelItem(i)
            item.setHidden(text.casefold() not in item.text(0).casefold())
            if not item.isHidden() and first is None:
                first = item
        self.repos.setCurrentItem(first)

    def selected(self):
        item = self.repos.currentItem()
        return item.text(0) if item and not item.isHidden() else ""

    def update_controls(self):
        client = self.client
        idle = not client.busy and not self.git.busy
        connected = bool(client.login)
        account = connected and idle
        selected = account and bool(self.selected())
        local = self.git.is_repo()
        repo = client.remotes.get(self.remote.currentData())
        branch = self.branch.currentData()
        oid = client.branches.get(branch, ("", ""))[0]
        self.user.setText("@" + client.login if connected else "Sin sesión")
        self.user.setToolTip(self.user.text())
        self.center.setCurrentWidget(
            self.list_page if connected and not self.code.text() else self.welcome
        )
        self.sign_in.setText("Agregar cuenta" if connected else "Iniciar sesión")
        style = "secondary" if connected else "primary"
        if style != self.sign_in.objectName():
            self.sign_in.setObjectName(style)
            self.sign_in.style().unpolish(self.sign_in)
            self.sign_in.style().polish(self.sign_in)
        self.refresh_btn.setText("Procesando…" if client.busy and not self.code.text() else "")
        self.sign_in.setEnabled(idle and bool(shutil.which("gh")))
        self.refresh_btn.setEnabled(idle)
        self.cancel_btn.setVisible(client.busy and not client.writing)
        self.more.setVisible(client.has_more)
        for btn in (self.logout, self.switch, self.terminal):
            btn.setVisible(connected)
            btn.setEnabled(account)
        self.create_btn.setEnabled(account)
        self.more.setEnabled(account)
        for btn in (self.link_btn, self.clone_btn, self.web):
            btn.setEnabled(selected)
        self.author.setEnabled(account and local)
        self.branch.setEnabled(idle and bool(client.branches))
        self.branch.setToolTip("Elegir qué rama subir. Los commits siempre se crean en la rama activa.")
        self.project.setEnabled(idle)
        self.commit_btn.setEnabled(idle and local)
        self.remote.setEnabled(idle and bool(client.remotes))
        self.remote.setToolTip(self.remote.currentText())
        ready = bool(repo and oid)
        self.push_btn.setEnabled(account and ready)
        if not local or not client.remotes:
            detail = "Vinculá un repositorio para publicar este proyecto."
        elif not repo:
            detail = "Elegí un remoto de github.com con una sola URL y sin credenciales."
        elif not ready:
            detail = "Creá el primer commit o elegí una rama local."
        else:
            detail = f"Último commit · {oid[:7]}"
            if branch != client.current_branch:
                detail += "  ·  No es la rama activa"
        self.detail.setText(detail)

    def open_web(self):
        if self.selected():
            QDesktopServices.openUrl(QUrl(HTTPS + self.selected()))

    def create(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Nuevo repositorio en GitHub")
        layout = QVBoxLayout(dialog)
        layout.addWidget(caption(f"Nombre del repositorio de @{self.client.login}"))
        field = QLineEdit(Path(self.git.repo_dir).name)
        field.selectAll()
        layout.addWidget(field)
        private = QCheckBox("Privado")
        private.setChecked(True)
        layout.addWidget(private)
        layout.addWidget(caption("Se creará vacío. Podés vincularlo y subir los commits después."))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Crear repositorio")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            self.client.create(field.text().strip(), private.isChecked())

    def link(self):
        repo = self.selected()
        default = "origin" if "origin" not in self.client.remotes else "github"
        note = "" if self.git.is_repo() else "\nSe iniciará Git en esta carpeta con la rama main."
        name, ok = QInputDialog.getText(
            self,
            "Vincular repositorio",
            f"{self.git.repo_dir}  →  {repo}{note}\nNombre del nuevo remoto",
            text=default,
        )
        if ok:
            self.client.link(name.strip(), repo)

    def clone(self):
        repo = self.selected()
        path = QFileDialog.getExistingDirectory(
            self, f"Clonar y abrir {repo} dentro de…", str(Path.home())
        )
        if path:
            self.client.clone(repo, path)

    def push(self):
        def confirm(login, repo, branch, oid):
            return ask(
                self,
                "Confirmar push",
                f"¿Subir los commits de {branch} hasta {oid[:7]} a {repo} ({self.remote.currentData()}), rama {branch}, "
                f"con @{login}?\n\nLos archivos sin commit quedan en tu equipo.",
            )

        self.client.push(self.remote.currentData(), self.branch.currentData(), confirm)

    def apply_theme(self, theme):
        self.theme = theme
        self.set_surface(theme["card_bg"], theme["card_border"], theme["is_dark"])
        self.logo.setPixmap(icon("cloud", theme["accent"]).pixmap(21, 21))
        self.refresh_btn.setIcon(icon("refresh", theme["accent"]))
        self.project.setIcon(icon("folder", theme["accent"]))
        for i in range(self.repos.topLevelItemCount()):
            self.repos.topLevelItem(i).setIcon(0, icon("book", theme["accent"]))
        self.setStyleSheet(f"""
            QComboBox {{ border-radius: 7px; }}
            QComboBox::drop-down {{ border: none; width: 24px; }}
            QComboBox::down-arrow {{ image: url("{(ASSETS / "select-arrow.svg").as_posix()}"); width: 14px; height: 14px; }}
            QSplitter::handle {{ background: {theme["card_border"]}; }}
            QLabel#accountName, QLabel#deviceCode {{ font-size: 18px; color: {theme["accent"]}; font-weight: bold; }}
            QLabel#error {{ color: {theme["red"]}; }}
            QPushButton#secondary, QPushButton#branchLink {{
                border-radius: 7px; background: {theme["surface"]}; color: {theme["text"]}; }}
            QPushButton#branchLink {{ text-align: left; color: {theme["accent"]}; font-weight: bold; }}
            QPushButton#secondary:hover, QPushButton#branchLink:hover {{ background: {theme["editor_selection"]}; }}
            QPushButton:disabled {{ color: {theme["text_muted"]}; }}
            QTreeWidget {{ background: {theme["card_bg"]}; border: none; outline: none; }}
            QTreeWidget::item {{ padding: 6px; }}
            QTreeWidget::item:selected {{ color: {theme["accent"]}; background: {theme["editor_selection"]}; }}
            QHeaderView::section {{ color: {theme["text_muted"]}; background: {theme["surface"]}; border: none; padding: 5px; }}
        """)
